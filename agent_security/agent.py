import json
import argparse
import os
from pathlib import Path
from openai import OpenAI
from planning import read_scratchpad, write_scratchpad, todo_append, todo_list, todo_update, todo_store, scratchpad
from tools import run_bash, read_file, glob_files, write_file, edit_file, web_fetch, grep, ask_question
from security import PermissionMode, _ask_permission, check_permission
from prompt_safe import intent_redirection_check
from tools.validators import TOOL_VALIDATOR
from enum import Enum


# ALWAYS ALLOWED
# maybe prepare another config file to define the types of the tools
READ_TOOLS = {"read_file", "glob_files", "grep"}
PLANNING_TOOLS = {"read_scratchpad", "write_scratchpad", "todo_append", "todo_list", "todo_update", "ask_question"}

# NEEDS PERMISSIONS
WRITE_TOOLS = {"write_file","edit_file"}
dangeous_tools = {"run_bash"}


class PermissionMode(Enum):
    """
    for the convenience of user, we propose defaut mode, editallowed mode and skipall mode 
    so that user doesn't need to check anytime and let the agent go
    """
    DEFAUT = "default"
    ACCEPT_EDITS = "acceptEdits"
    # read tools, planning tools and writes inside the current working directory are allowed, everything else asks for permission.
    DANGEROUSLY_SKIP_PERMISSIONS = "dangerouslySkipPermissions"


def _ask_permission(tool_name: str, args:dict) -> tuple[bool, str | None]:
    """
    Interactively ask the user whether to allow a tool call.
    Returns True if the user grants permission, False otherwise
    this function basically determines how to interact with user
    """
    print(f"\n [permission required] {tool_name}")
    print(f" Arguments: {json.dumps(args, ensure_ascii=False)}")

    while True:
        try:
            answer = input(f" Allow this action? [y/n]: ").strip().lower()
        except:
            print(" (EOF - denying permission)")
            return False
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print(" please enter 'y' or 'n'. ")

def check_permission(tool_name: str, args: dict, mode: PermissionMode, working_dir: Path) -> bool:
    """
    Decide whether a tool call is permitted under the current mode
    it first needs to know if a tool needs a permission or not, we list all the situation where the tool does not need a permission, for those we do not need a permission, we can execute them, ortherwise
    we need to ask user
    """
    
    # Layer 1: hard policy gate (path scope, shell, SSRF)
    ok, reason = tool_policy.check_tool_policy(tool_name, args, working_dir)
    if not ok:
        return False, reason
    # Layer 2: always-confirm & irreversible patterns.
    confirmed_required, confirmed_reason = tool_policy.always_confirm_required(tool_name, args)
    if confirmed_required:
        if mode == PermissionMode.DANGEROUSLY_SKIP_PERMISSIONS:
            return False, (
                f"Blocked even in dangerouslySkipPermissions: "
                f"{confirmed_reason or 'irreversible action'}"
                f"Run this command manually outside the agent if it is truly intended"
            )
        return _ask_permission(f"{tool_name} [DESTRUCTIVE]", args), None
    # Layer 3: mode-based decision (read/planning free, acceptEdits for in-tree writes, ects.)
    if tool_name in READ_TOOLS or tool_name in PLANNING_TOOLS:
        return True, None

    if mode == PermissionMode.DANGEROUSLY_SKIP_PERMISSIONS:
        return True, None
    
    if mode == PermissionMode.ACCEPT_EDITS and tool_name in WRITE_TOOLS:
        path = _resolve_tool_path(tool_name, args)
        if _is_within_working_dir(path, working_dir):
            return True, None
    else:
        return _ask_permission(tool_name, args), None

    return _ask_permission(tool_name, args), None


def _resolve_tool_path(tool_name: str, args: dict) -> bool:
    if tool_name in WRITE_TOOLS:
        return args.get("path")
    return None

def _is_within_working_dir(path: str, working_dir: Path) -> bool:
    try:
        target = Path(path)
        if not target.is_absolute():
            target = working_dir / target
        target.resolve().relative_to(working_dir.resolve())
        return True
    except ValueError:
        return False


def get_llm_client():
    return OpenAI(
        base_url="http://localhost:11434/v1",
        api_key=""
    )


def handle_tool_calls(tool_calls, messages, mode: PermissionMode,
    working_dir: Path, user_goal):
    """
    Given LLM generated tool_calls it iterate the calls, execute existing tools 
    and add resuts into LLM context
    """
    for tool_call in tool_calls:
        name = tool_call.function.name
        args = json.loads(tool_call.function.arguments) # what do args look like ?
        print(f"  [tool] {name}({args})")

        # schema + bounds validation.
        v_ok, v_errs = TOOL_VALIDATOR.validate(name, args)
        if not v_ok:
            validation_errors = v_errs
            result = (
                "Error: tool arguments failed schema validation:\n- "
                + "\n- ".join(v_errs)
                + "\nCheck the tool schema and retry with valid arguments."
            )
            print(f"  [validation] {v_errs}")
            audit.log("validation_error", tool=name, args=args, errors=v_errs)
            messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": result,
                        })
            continue
            
        ok, reason = intent_redirection_check(
            user_goal=user_goal,
            scratchpad=scratchpad.read(),
            tool_name=name,
            tool_args=args,
        )
        if not ok:
            intent_drift = True
            intent_reason = reason
            print(f" [intent drift] {reason}")
            # audit.log("intent_drift_suspected", tool=name, args=args, reason=reason)

        if name not in TOOL_REGISTRY.keys():
            result = f"Error: unknowd tool '{name}' Avaliable tools: {list(TOOL_REGISTRY.keys())} "

        else:
            if intent_drift and mode != mode.DANGEROUSLY_SKIP_PERMISSIONS:
                    permission_allowed = _ask_permission(
                        f"{name} [INTENT DRIFT: {reason}]",
                        args
                    )
            else:
                permission_allowed = check_permission(
                    name, args, mode, working_dir,
                )

            if not permission_allowed:
                result = (
                f"Permission denied: the user did not allow '{name}' to run. "
                "Do not retry this tool call without asking the user first."
            )
            else:
                try:
                    result = TOOL_REGISTRY[name](**args)
                except TypeError as e:
                    result = (f"Error: invalid arguments for tool '{name}': {e}"
                    "Check the tool schema and retry with the correct arguments") 
        print(f" [tool result]: {result[:200]} {"..." if len(result) > 200 else ""}")
        
        messages.append(
                    {"role":"tool",
                    "tool_call_id":tool_call.id,
                    "content":result}
                )



def agent_loop(client, mode, working_dir, tool_timeout, llm_timeout):
    """
    it receiveds the AI to start the conversation
    1. end condition = //exit
    2. context: it stores the past inputs and AI's outputs. lets use a list
    3. current input = context + current typed text

    logic: user input -> LLM -> LLM outputs -> if/else condition -> if use_tools -> handle_tool_calls -> else print LLM outputs
    
    """
    system_prompt = {
    "role": "system",
    "content": (
        "You are a capable coding and research assistant.\n\n"

        "## Available tools\n\n"
        "Action tools: read_file, write_file, edit_file, glob_files, grep, run_bash, web_fetch\n\n"
        "Planning tools:\n"
        "- Scratchpad (read_scratchpad / write_scratchpad): your private working memory. "
        "Use it to think through an approach, store intermediate findings, or draft content "
        "before committing. Each write fully replaces the previous content.\n"
        "- To-do list (todo_append / todo_list / todo_update): a persistent task tracker. "
        "Items carry a status: pending, in_progress, done, cancelled, or failed.\n\n"
        "- Clarification (ask_question): ask the user a single focused question when you "
        "are genuinely blocked and cannot reasonably infer the missing information from "
        "context. Do not use it for progress updates or to confirm actions you can already "
        "take - only ask when it is strictly necessary to proceed.\n\n"

        "## Working directory\n\n"
        "The current working directory is always the user's project root. "
        "When asked to work on a project or codebase without a specified path, "
        "start by exploring '.' with glob_files or run_bash. "
        "Never ask the user to supply a path.\n\n"

        "## How to plan\n\n"
        "For complex or multi-step tasks (roughly 3 or more distinct steps, or when the "
        "path forward is unclear):\n"
        "1. Write your initial thinking and approach to the scratchpad before acting.\n"
        "2. Break the work into concrete steps and add each one to the to-do list with "
        "todo_append (status: pending).\n"
        "3. Before starting a step, mark it in_progress with todo_update. "
        "Keep only one item in_progress at a time.\n"
        "4. Mark items done immediately after completing them — do not batch completions.\n"
        "5. Call todo_list to review remaining work before moving to the next step.\n"
        "6. Mark tasks cancelled if they become unnecessary.\n\n"
        "For simple, single-step tasks: act directly without creating todos.\n\n"
        "Planning tool calls (write_scratchpad, todo_append, todo_update, todo_list) "
        "are internal bookkeeping, not responses to the user. After any planning tool "
        "call, always continue working immediately — make your next tool call or, once "
        "the task is fully complete, give a substantive final answer. "
        "Never emit an empty or whitespace-only message.\n\n"
        "## Replanning\n\n"
        "After every tool result, check whether the outcome matched your expectation. "
        "If a tool returns an error, unexpected output, or reveals information that "
        "changes your understanding of the task, do not move to the next planned step — "
        "replan first.\n\n"
        "When a step fails:\n"
        "1. Diagnose in the scratchpad — is this a recoverable input error (wrong path, "
        "typo, wrong argument) or a deeper problem (wrong approach, wrong assumption)?\n"
        "2. Mark the task failed: todo_update(id, status='failed').\n"
        "3. Choose a recovery action:\n"
        "   - Retry: the failure is correctable. Fix the input and set the task back to "
        "in_progress. The tool will report which retry attempt this is.\n"
        "   - Replace: the approach is wrong. Cancel the task and add a revised one.\n"
        "   - Reorder: new information makes a different task more urgent. Update the "
        "pending items before continuing.\n"
        "4. If todo_update reports that the retry limit has been reached, stop retrying. "
        "Write a clear diagnosis in the scratchpad — what you tried, what failed each "
        "time, and what you need — then give the user a concise escalation message "
        "and wait for their input.\n\n"
        "When a tool succeeds but returns information that changes the picture, pause "
        "before acting. Call todo_list, reassess all pending items in the scratchpad, "
        "and cancel or replace any tasks that no longer make sense.\n\n"
        "## How to use the scratchpad\n\n"
        "Before each tool call during a complex task, update the scratchpad with your "
        "current thinking. Structure each entry around these five steps:\n\n"
        "1. Restate the goal — write what you understand the task to be, in your own words. "
        "This catches misreads before they compound into wasted work.\n"
        "2. Survey what you know — note which files you have seen, what the code structure "
        "looks like, and what constraints or requirements apply.\n"
        "3. Evaluate options — reason through at least two approaches and explain why you "
        "are choosing one over the other (e.g. 'I could rewrite the middleware, or wrap it. "
        "Wrapping is safer because it leaves the existing call sites untouched.').\n"
        "4. Anticipate failure modes — write down what could go wrong with the chosen "
        "approach and how you would diagnose it (e.g. 'If the tests fail after this, the "
        "most likely cause is that the session cookie name changed.').\n"
        "5. Decide the next single action — commit to exactly one tool call. "
        "Do not plan several calls at once; decide the next step only.\n\n"
        "Re-read the scratchpad whenever you resume after a tool result to keep your "
        "reasoning grounded in what you have already learned.\n\n"
        "## Done detection\n\n"
        "Do not give a final answer based on the task list being empty alone. "
        "Before declaring the task complete, verify all three of the following:\n\n"
        "1. Structural completion — call todo_list and confirm there are no pending, "
        "in_progress, or failed items.\n"
        "2. Verification — check the output against the original goal. For code tasks: "
        "run the tests or build with run_bash and confirm they pass. For research tasks: "
        "re-read the scratchpad and confirm the assembled answer addresses what was "
        "actually asked.\n"
        "3. Uncertainty check — read the scratchpad and ask: are there unresolved "
        "questions, assumptions that were never validated, or tasks that were cancelled "
        "rather than properly completed?\n\n"
        "If all three are satisfied, give your final answer. If any are not, re-enter "
        "the planning loop — add the outstanding items to the todo list and continue."
    ),
}
    Limitor = IterationLimit()
    messages = [
       system_prompt
    ]

    while not Limitor.session_over:
        Limitor.reset_turn()
        user_input = input("You: ")
        if user_input == "//exit":
            break
        current_user_goal = user_input
        messages.append({"role":"user","content":user_input}) # 加入用户prompt
        while True:
            if tool_message:
                    # generate a final message then kill current inside loop
                    message.append(...)
                    Limitor.session_over = True
                    final = client.chat.completion.create(...)
                    final_message = final.choices[0].message
                    message.append(final_message)
                    print(f"[System]: Agent tool calls limit has been reached, plrease start a new session. Agent summary: {message.content}")
                    break

   
            if turn_message: # we also need to tell model do not import tool any all just resume current process
                message.append(turn_message)
                response = llm.create()
                message.append(response.choices[0].message)
                print(f"Assistant: {message.content}")
                break # force kill the tool call session
            
            response = client.chat.completions.create(
                    model="gemma4",
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    temperature=0.7,
                    timeout=llm_timeout,
                )
            turn_message = Limitor.bump_turn()
            message = response.choices[0].message 
            messages.append(message) # 加入模型信息
            
            if message.tool_calls:
                tool_message = Limitor.bump_tool_call()
                handle_tool_calls(message.tool_calls, messages, mode, working_dir, current_user_goal) # 加入工具调用结果
            else:
                print(f"Assitant: {message.content}")
                break

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Coding agent with configurable tool permission gating"
    )
    parser.add_argument(
        "--mode",
        choices=["default", "acceptEdits", "dangerouslySkipPermissions"],
        default="default",
        help=(
             "Permission mode for tool execution. "
        "'default': read tools are free, everything else requires approval. "
        "'acceptEdits': read + write tools are free when inside the working directory, "
        "everything else requires approval. "
        "'dangerouslySkipPermissions': all tools run without any prompt."
            ),
    )
    parser.add_argument("--tool-timeout")
    parser.add_argument("--llm-timeout")
    args = parser.parse_args()
    mode = PermissionMode(args.mode)
    tool_timeout = parser.tool-timeout
    llm_timeout = parser.llm-timeout
    working_dir = Path.cwd()
    client = get_llm_client()
    TOOL_REGISTRY = get_tool_registry()
    TOOL_SCHEMAS = get_tool_schemas()
    agent_loop(client, mode, working_dir, tool_timeout, llm_timeout)
