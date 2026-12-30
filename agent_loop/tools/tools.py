import subprocess
import glob as glob_module
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlparse
from bs4 import BeautifulSoup


MAX_READ_CONTENT = 2 * 1024 * 1024


def run_bash(command:str) -> str:
    """
    Run a bash command and return its output
    LLM can run any commands on the computer
    """

    result = subprocess.run(
        command, shell=True, text=True, capture_output=True)
    output = result.stdout
    if result.stderr:
        output += f"\nSTDERR:\n{result.stderr}"
    return output or "(no output)"

def read_file(path: str, offset: int =1, limit: int = 200) -> str:
    """
    Read lines from a file, with optional offset and limite
    """
    p = Path(path)
    if not p.exists():
        return f"Error: file not found: {path}"
    lines = p.read_text(errors="replace").splitlines()
    selected = lines[offset -1: offset - 1 + limit]
    return "\n".join(f"{offset + i}: {line}" for i, line in enumerate(selected))

def glob_files(pattern: str, path: str =".") -> str:
    """
    Find files matching a glob pattern inside a directory
    """
    matches = glob_module.glob(f"{path}/**/{pattern}", recursive=True) # search files in all subfolders of given path
    matches += glob_module.glob(f"{path}/{pattern}")
    unique = sorted(set(matches))
    return "\n".join(unique) if unique else "(no matches)"

def write_file(path: str, content: str) -> str:
    """
    Write content to a file, creating it if it does not exist
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True) # create the path if it doesn't exist
    p.write_text(content)
    return f"Wrote {len(content)} bytes to {path}"

def edit_file(path: str, old_string: str, new_string: str) -> str:
    """
    Replace the first occurence of old_string with new_string in a file
    it is the go-to tool for coding agents that need to patch specific lines without rewriting everything.
    """
    p = Path(path)
    if not p.exists():
        return f"Error file not found: {path}"
    original = p.read_text()
    if old_string not in original:
        return f"Error string not found in {path}"
    p.write_text(original.replace(old_string, new_string, 1))
    return f"Edited {path}"

def web_fetch(url: str) -> str:
    """
    Fetch a URL and return its full plain-text content (up to 2MB)
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return f"Error fetching {url}: unsupported scheme '{parsed.scheme}'"
    req = urllib.request.Request(url, headers={"User-Agent": "agent/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            charset = resp.headers.get_content_charset() or "utf-8" # to know the encoding type
            raw = resp.read(MAX_READ_CONTENT).decode(charset, errors="replace")

        # NOTE: here we will have all the content of the html like <title> <nav> <article> ...
        soup = BeautifulSoup(raw, "html.parser")
        text = soup.get_text(separator="\n", strip=True)
        return re.sub(r"\n{3,}", "\n\n", text).strip() # r"\n{3,}" 3 times or more new line
    except Exception as e:
        return f"Error fetching {url}: {e}"

def grep(pattern: str, path: str = ".", include: str = "*") -> str:
    """Search file contents for a regex pattern, optionally filtering by filename glob."""
    results = []
    for filepath in glob_module.glob(f"{path}/**/{include}", recursive=True):
        fp = Path(filepath)
        if not fp.is_file():
            continue
        try:
            for i, line in enumerate(fp.read_text(errors="replace").splitlines(), 1):
                if re.search(pattern, line):
                    results.append(f"{filepath}:{i}: {line}")
        except OSError:
            pass
    return "\n".join(results) if results else "(no matches)"


def ask_question(question: str) -> str:
    """
    This function allows agent to generate a question and receive users answer
    this is an interactive function
    """

    print(f"\n [agent]: {question}")
    try:

        answer = input(" Your anwer: ").strip()
    except EOFError:
        return ("no answer - EOF")
    return answer if answer else "(no answer provided)"