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
