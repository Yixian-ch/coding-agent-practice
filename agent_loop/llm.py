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


def get_llm_client():
    return OpenAI(
        base_url="http://localhost:11434/v1",
        api_key=""
    )


def get_tool_registry():
    return {
        "run_bash":          run_bash,
        "read_file":         read_file,
        "glob_files":        glob_files,
        "grep":              grep,
        "write_file":        write_file,
        "edit_file":         edit_file,
        "web_fetch":          web_fetch,
        "todo_append":       todo_append,
        "todo_list":         todo_list,
        "todo_update":       todo_update,
        "read_scratchpad":   read_scratchpad,
        "write_scratchpad":  write_scratchpad,
        "ask_question":      ask_question,
    }

def get_tool_schemas():
    return [
        {
            "type": "function",
            "function": {
                "name": "run_bash",
                "description": "Run a bash command on the user's machine and return the output.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The bash command to execute.",
                        }
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read lines from a file. Returns lines prefixed with line numbers.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute or relative path to the file."},
                        "offset": {"type": "integer", "description": "First line to read (1-indexed). Defaults to 1."},
                        "limit": {"type": "integer", "description": "Maximum number of lines to return. Defaults to 200."},
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "glob_files",
                "description": "Find files matching a glob pattern (e.g. '**/*.py') inside a directory.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "Glob pattern to match against file names."},
                        "path": {"type": "string", "description": "Root directory to search in. Defaults to '.'."},
                    },
                    "required": ["pattern"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "grep",
                "description": "Search file contents for a regex pattern and return matching lines with file paths and line numbers.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "Regular expression to search for."},
                        "path": {"type": "string", "description": "Directory to search in. Defaults to '.'."},
                        "include": {"type": "string", "description": "Filename glob to restrict which files are searched (e.g. '*.py'). Defaults to '*'."},
                    },
                    "required": ["pattern"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Write content to a file, creating it (and any missing parent directories) if it does not exist.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path of the file to write."},
                        "content": {"type": "string", "description": "Full content to write to the file."},
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "edit_file",
                "description": "Replace the first occurrence of a string in a file with a new string.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path of the file to edit."},
                        "old_string": {"type": "string", "description": "Exact string to find and replace."},
                        "new_string": {"type": "string", "description": "String to replace it with."},
                    },
                    "required": ["path", "old_string", "new_string"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "web_fetch",
                "description": (
                    "Fetch a public URL (http/https only) and return its full plain-text content (up to 2 MB)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "The URL to fetch (http/https)."},
                    },
                    "required": ["url"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_scratchpad",
                "description": (
                    "read the content of the scratchpad"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "write_scratchpad",
                "description": (
                    "Write into the scratchpad. The previous content will be overwritten"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string", "description": "the new content that overwrits the previous content in scratchpad"}
                    },
                    "required": ["content"]
                }
            }
        },
        {
            "type": "function",
            "function":{
                "name":"todo_append",
                "description":(
                    "Append a new todo item to the todo list"
                ),
                "parameters":{
                    "type": "object",
                    "properties":{
                        "id":{"type":"string", "description": "A unique id for this todo item, e.g. '1' or 'setup-db'. Must not already exist in the list."},
                        "content":{"type":"string", "description": "What this todo item is about."},
                        "status":{
                            "type":"string",
                            "enum": ["pending", "in_progress", "done", "cancelled", "failed"],
                            "description": "The starting status of this todo item. Usually 'pending'."
                        }
                    },
                    "required": ["id", "content", "status"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "todo_list",
                "description": (
                    "Show the todo list: a count of items per status, then every item as "
                    "[id] content (status), with the retry count if the item has been retried."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "include_completed": {
                            "type": "boolean",
                            "description": "If true, also show items whose status is 'done' or 'cancelled'. If false, show only unfinished items."
                        }
                    },
                    "required": ["include_completed"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "todo_update",
                "description": (
                    "Change the content and/or status of an existing todo item, found by its id. "
                    "Give at least one of content or status. Setting a 'failed' item back to "
                    "'pending' or 'in_progress' counts as one retry."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "The id of the todo item to update."},
                        "content": {"type": "string", "description": "New content for the item. Leave out to keep the current content."},
                        "status": {
                            "type": "string",
                            "enum": ["pending", "in_progress", "done", "cancelled", "failed"],
                            "description": "New status for the item. Leave out to keep the current status."
                        }
                    },
                    "required": ["id"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "ask_question",
                "description": (
                    "Ask the user a clarifying question and wait for their answer. "
                    "Use this when you are missing information required to complete the task "
                    "and cannot reasonably infer it from context. "
                    "Ask one focused question at a time. "
                    "Do not use this for progress updates or to confirm actions you can already "
                    "take - only ask when you are genuinely blocked."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "The question to ask the user.",
                        },
                    },
                    "required": ["question"],
                },
            },
        }
    ]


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

    messages = [
       system_prompt
    ]

    while True:
        user_input = input("You: ")
        if user_input == "//exit":
            break
        current_user_goal = user_input
        messages.append({"role":"user","content":user_input})
        while True:
            response = client.chat.completions.create(
                model="gemma4",
                messages=messages,
                tools=TOOL_SCHEMAS,
                temperature=0.7,
                timeout=llm_timeout,
            )
            message = response.choices[0].message 
            messages.append(message)
            if message.tool_calls:
                handle_tool_calls(message.tool_calls, messages, mode, working_dir, current_user_goal)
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
