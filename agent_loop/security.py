import json

from pathlib import Path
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




def _ask_permission(tool_name: str, args:dict) -> bool:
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
    
    if tool_name in READ_TOOLS or tool_name in PLANNING_TOOLS:
        return True

    if mode == PermissionMode.DANGEROUSLY_SKIP_PERMISSIONS:
        return True
    
    if mode == PermissionMode.ACCEPT_EDITS and tool_name in WRITE_TOOLS:
        path = _resolve_tool_path(tool_name, args)
        if _is_within_working_dir(path, working_dir):
            return True
    else:
        return _ask_permission(tool_name, args)

    return _ask_permission(tool_name, args)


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


