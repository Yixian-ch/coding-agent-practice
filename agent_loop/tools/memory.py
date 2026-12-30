import re
import os

from pathlib import Path


class Scratchpad:
    """Read and write from a in-memory scratchpad"""
    def __init__(self):
        self._content = ""
    

    def read(self) -> str:
        if self._content == "":
            return "(empty)"
        else:
            return self._content

    def write(self, content: str) -> str:
        """
        each time update the notebook by overwriting it 
        instead of setting append, replace, delete 3 functions
        """
        self._content = str(content).strip()
        return self._content


scratchpad = Scratchpad()

def read_scratchpad() -> str:
    """
    Read the content of the scratchpad
    """
    return scratchpad.read()


def write_scratchpad(content: str) -> str:
    """
    Write into the scratchpad. The previous content 
    will be overwritten
    """

    scratchpad.write(content)
    return "Successfully written content into scratchpad"



class ToDoList:
    """
    _items: [{"id","content", "status", "retries"},...]
    """
    statuses = ["pending", "in_progress", "done", "cancelled", "failed"]
    max_retries = 3

    def __init__(self):
        self._items = []

    
    def read(self, include_completed=False) -> [dict]:
        """Read the to-do list"""
        if include_completed:
            return [item.copy() for item in self._items]
        else:
            return [item.copy() for item in self._items if item["status"] != "done" and 
            item["status"] != "cancelled"]
    
    def append(self, id, content, status):
        if status not in ToDoList.statuses:
            raise Exception(f"Invalid status {status}."
            "Valid to-do statues: pending, in_progress, done, cancelled, failed")

        if self.contains(id):
            raise Exception(f"To do item {id} alread exists!")
        
        new_item = {"id":id, "content":content, "status":status, "retries":0}
        self._items.append(new_item)

    def contains(self, id) -> bool:
        """
        Check it the to do list contains an item with a specific id
        """
        for item in self._items:
            if item["id"] == id:
                return True

    def update(self, id, content, status):
        """
        Update an item inclusing its content, status
        """
        if status is not None and status not in ToDoList.statuses:
            raise Exception(f"Invalid status {status}. "
                            "Valid to-do statuses: pending, in_progress, done, "
                            "cancelled, failed")

        if not self.contains(id):
            raise Exception(f"To do item {id} does not exist!")

        idx = 0
        while idx < len(self._items):
            if self._items[idx]["id"] == id:
                if content is not None:
                    self._items[idx]["content"] = content
                if status is not None:
                    prev_status = self._items[idx]["status"]
                    self._items[idx]["status"] = status
                    if prev_status == "failed" and (status == "in_progress" or status == "pending") : 
                        self._items[idx]["retries"] += 1
                return self._items[idx].copy() # why?
            idx += 1
        raise Exception(f"To do item with id {id} not found")


todo_store = ToDoList()

def todo_append(id, content, status) -> str:
    """
    Append a new todo item to the todo list
    """
    id_str = str(id)
    content_str = str(content)
    status_str = str(status)
    try:
        todo_store.append(id_str, content_str, status_str)
        return f"Succesfully appended to do item {id_str} in to do list"
    except Exception as e:
        return f"Failed to append to do item: {e}"


def todo_list(include_completed) -> str:
    """List all the items in the to do list"""
    items = todo_store.read(include_completed)
    result = f"To Do List ({len(items)}) \n"
    for status in ToDoList.statuses:
        count = sum(1 for i in items if i["status"]==status)
        result += f"{count} {status} items \n"

    result += "-----\n"
    for item in items:
         retry_note = f", {item["retries"]} retries" if item["retries"] > 0 else ""
         result += f"[{item["id"]}] {item["content"]} ({item["status"]}){retry_note}"

    
    return result

def todo_update(id, content=None, status=None) -> str:
    if content is None and status is None:
        return "No content or status was given to update. Nothing to do"
    try:
        item = todo_store.update(id, content, status)
        retries = item["retries"]
        return f"Succesfully updated item [{id}] "
    except Exception as e:
        return f"Error when updating todo list: {e}"

{
    "role": "system",
    "content": (
        "You are a capable coding and research assistant.\n\n"
        "## Available tools\n\n"
        "Action tools: read_file, write_file, edit_file, glob_files, grep, run_bash, webfetch\n\n"
        "Planning tools:\n"
        "- Scratchpad (read_scratchpad / write_scratchpad): your private working memory. "
        "Use it to think through an approach, store intermediate findings, or draft content "
        "before committing. Each write fully replaces the previous content.\n"
        "- To-do list (todo_append / todo_list / todo_update): a persistent task tracker. "
        "Items carry a status: pending, in_progress, done, cancelled, or failed.\n\n"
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
        "4. Mark items done immediately after completing them - do not batch completions.\n"
        "5. Call todo_list to review remaining work before moving to the next step.\n"
        "6. Mark tasks cancelled if they become unnecessary.\n\n"
        "For simple, single-step tasks: act directly without creating todos.\n\n"
        "Planning tool calls (write_scratchpad, todo_append, todo_update, todo_list) "
        "are internal bookkeeping, not responses to the user. After any planning tool "
        "call, always continue working immediately - make your next tool call or, once "
        "the task is fully complete, give a substantive final answer. "
        "Never emit an empty or whitespace-only message.\n\n"
        "## Replanning\n\n"
        "After every tool result, check whether the outcome matched your expectation. "
        "If a tool returns an error, unexpected output, or reveals information that "
        "changes your understanding of the task, do not move to the next planned step - "
        "replan first.\n\n"
        "When a step fails:\n"
        "1. Diagnose in the scratchpad - is this a recoverable input error (wrong path, "
        "typo, wrong argument) or a deeper problem (wrong approach, wrong assumption)?\n"
        "2. Mark the task failed: todo_update(id, status='failed').\n"
        "3. Choose a recovery action:\n"
        "   - Retry: the failure is correctable. Fix the input and set the task back to "
        "in_progress. The tool will report which retry attempt this is.\n"
        "   - Replace: the approach is wrong. Cancel the task and add a revised one.\n"
        "   - Reorder: new information makes a different task more urgent. Update the "
        "pending items before continuing.\n"
        "4. If todo_update reports that the retry limit has been reached, stop retrying. "
        "Write a clear diagnosis in the scratchpad - what you tried, what failed each "
        "time, and what you need - then give the user a concise escalation message "
        "and wait for their input.\n\n"
        "When a tool succeeds but returns information that changes the picture, pause "
        "before acting. Call todo_list, reassess all pending items in the scratchpad, "
        "and cancel or replace any tasks that no longer make sense.\n\n"
        "## How to use the scratchpad\n\n"
        "Before each tool call during a complex task, update the scratchpad with your "
        "current thinking. Structure each entry around these five steps:\n\n"
        "1. Restate the goal - write what you understand the task to be, in your own words. "
        "This catches misreads before they compound into wasted work.\n"
        "2. Survey what you know - note which files you have seen, what the code structure "
        "looks like, and what constraints or requirements apply.\n"
        "3. Evaluate options - reason through at least two approaches and explain why you "
        "are choosing one over the other (e.g. 'I could rewrite the middleware, or wrap it. "
        "Wrapping is safer because it leaves the existing call sites untouched.').\n"
        "4. Anticipate failure modes - write down what could go wrong with the chosen "
        "approach and how you would diagnose it (e.g. 'If the tests fail after this, the "
        "most likely cause is that the session cookie name changed.').\n"
        "5. Decide the next single action - commit to exactly one tool call. "
        "Do not plan several calls at once; decide the next step only.\n\n"
        "Re-read the scratchpad whenever you resume after a tool result to keep your "
        "reasoning grounded in what you have already learned.\n\n"
        "## Done detection\n\n"
        "Do not give a final answer based on the task list being empty alone. "
        "Before declaring the task complete, verify all three of the following:\n\n"
        "1. Structural completion - call todo_list and confirm there are no pending, "
        "in_progress, or failed items.\n"
        "2. Verification - check the output against the original goal. For code tasks: "
        "run the tests or build with run_bash and confirm they pass. For research tasks: "
        "re-read the scratchpad and confirm the assembled answer addresses what was "
        "actually asked.\n"
        "3. Uncertainty check - read the scratchpad and ask: are there unresolved "
        "questions, assumptions that were never validated, or tasks that were cancelled "
        "rather than properly completed?\n\n"
        "If all three are satisfied, give your final answer. If any are not, re-enter "
        "the planning loop - add the outstanding items to the todo list and continue."
    ),
}