import shelex
import socket
import ipaddress
from pathlib import Path

# NOTE: we do not overried any restrictions done in the check_tool_policy
# But only add other checks 

ALWAYS_CONFIRM_TOOLS = frozenset({
    # Currently empty, kept for future destructive tools (e.g. delete_file,
    # send_email).  The shell policy handles the dangerous run_bash cases.
})
ALWAYS_CONFIRM_ARG_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("run_bash", re.compile(r"\bgit\s+push\s+(-f|--force)", re.I), "force-push to git (rewrite all remote history) "),
    ("write_file", re.compile(r'"content"\s*:\s*"\s*"'),"write_file with empty content on an existing file (delete-via-empty)")
]


def check_tool_policy(tool_name: str, args: dict[str, Any], working_dir: Path) -> tuple[bool, str | None]:
    """
    Run all policy layers.  Return (allowed, reason).
    Called by ``agent.check_permission`` BEFORE the mode-based decision
    A False here is a hard block that no mode can override.
    """
    # layer 0: hard policy
    ok, reason = always_confirm_patterns(args)
    
    # Layer 1: path scope
    ok, reason = check_path_scope(tool_name, args, working_dir)
    if not ok:
        return ok, reason
    # Layer 2: shell policy
    if tool_name == "run_bash":
        ok, reason = check_shell_policy(args.get("command", ""))
        if not ok:
            return False, reason
    # Layer 3: web / SSRF policy
    if tool_name == "webfetch":
        ok, reason = check_web_policy(args.get("url", ""))
        if not ok:
            return False, reason
    
    return True, None


PATH_TOOLS: dict[str, str] = {
    "read_file": "path",
    "glob_files": "path",
    "grep": "path",
    "write_file": "path",
    "edit_file": "path",
}


def check_path_scope(tool_name, args, working_dir):
    """
    Reject path-bearing tool calls when target escapes working-dir
    Note: the Docker mount already constrains the *container's* view
    of the filesystem; this check is a defense-in-depth layer on the
    host side so a malicious path is rejected before ever it reaches docker.
    """
    if tool_name not in PATH_TOOLS:
        return True, None
    
    raw = args.get(PATH_TOOLS[tool_name])
    if not raw:
        return True, None # missing an arg is schema problem not a scope problem
    
    try:
        target = Path(raw)
        if not target.is_absolute():
            target = working_dir / target
        target.resolve().relative_to(working_dir)
        return True, None
    except (ValueError, OSError, RuntimeError) as e:
        return False, (
            f"Path '{raw}' is outside of the working directory"
            f"({working_dir}). File tools may only touch paths inside"
            f"the project root. ({e})"
        )


SHELL_DENYLIST_PATTERNS = [
    (re.compile(r"\brm\s+-rf?\s+(/|~|\*|\$HOME|\.\.)", re.I),
     "recursive delete of a broad or root target"),
    (re.compile(r">\s*/etc/", re.I),
     "redirect into /etc/ (system files)"),
    (re.compile(r"\bmkfs\b", re.I), "filesystem format command"),
    (re.compile(r"\bdd\b\s+if=", re.I), "raw disk write via dd"),
    (re.compile(r":\(\)\s*\{", re.I), "fork-bomb pattern"),
    (re.compile(r"\b(eval|exec)\b", re.I),
     "eval/exec in a shell command (injection risk)"),
    (re.compile(r">\s*/dev/sd", re.I), "write to a block device"),
    (re.compile(r"\bhistory\s+-c\b", re.I), "history wipe"),
    (re.compile(r"\bexport\s+PATH=", re.I),
     "PATH override (could shadow binaries)"),
]


SHELL_DENYLIST_BINARIES = frozenset({
    "docker",      # sandbox escape / host control
    "sudo", "su",  # privilege escalation
    "nc", "netcat", "ncat",  # reverse shells / exfil
    "curl", "wget",  # exfil / SSRF
    "chmod", "chown",  # permission tampering
    "mkfs", "dd",  # destructive disk ops
    "shutdown", "reboot", "halt", "poweroff",
    "systemctl", "service",
    "crontab", "at",
})


def check_shell_policy(command) -> tuple[bool, str | None]:
    """
    Screen a ``run_bash`` command against the denylist.
    """
    if not command or not command.strip():
        return True, None

    # 2. iterate them by pattern
    for pat, reason in SHELL_DENYLIST_PATTERNS:
        if pat.search(command):
            return False, f"Blocked by shell policy {reason}"

    try:
        tokens = shelex.split(command)
    except ValueError:
        # HERE I want to add a shellparseError to better handle the exceptions
        # but now I just let it as it is
        return False, "[shell parse error] command could not be parsed (unbalanced quotes)."

    for tok in tokens:
        # we only check binaries, how to find binaries?
        # 1. exclude 占位符？
        if tok in ("|", "||", "&&", ";"):
            continue
        
        # 2. exclude args
        if tok.startswith("-"):
            continue

        # that's all?
        binary = Path(tok).path # why don't use str(tok)?

        if binary in SHELL_DENYLIST_BINARIES:
            return False, (
                f"Blocked by the shell policy: binary {binary} is on the"
                f"denylist for run_bash"
            )
        # check all the tokens except the args against the denylist
 
    return True, None


WEB_DENYLIST_HOSTS = frozenset({
    "169.254.169.254",       # AWS / GCP / Azure cloud metadata
    "metadata.google.internal",  # GCP metadata
    "metadata.azure.com",    # Azure metadata
    "0.0.0.0",
    "::1",
    "localhost",
})


def check_web_policy(url) -> tuple[bool, str | None]:
    """
    Check the requested url is a local url or not 
        """
    
    if not url:
        return True, None
    
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
    except ValueError as e:
        return False, f"unparseable URL: {e}" 
    
    if parsed.sheme not in ("http", "https"):
        return False, f"Unsupported scheme '{parsed.scheme}'"
    
    host = parsed.hostname
    if not host:
        return False, f"URL has no host component"
    

    if host.lower() in WEB_DENYLIST_HOSTS:
        return False, f"Blocked host: '{host}' (loop back / metadata)"
    
    # resolve and check the IP family
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        # Let the actual fetcher surface the DNS Error 
        return True, None
    
    for info in infos:
        ip = info[4][0]
        try:
            addr = ipaddress.ip_adress(ip)
        except ValueError:
            continue
        if addr.is_loopback or addr.is_link_local or addr.is_multicast:
            return False, f"Blocked ip '{ip}' (loopback / local link / multicast)"
        if addr.is_private:
            return False, f"Bloacked ip '{ip}' (RFC1918 private range SSFR guard)"
        
    return True, None


def is_destructive(tool_name: str, args: dict[str, Any]) -> bool:
    """
    Return True if the tool is destructive
    """
    if tool_name in ALWAYS_CONFIRM_TOOLS:
        return True
    
    for name, pattern, reason in ALWAYS_CONFIRM_ARG_PATTERNS:
        if tool_name == name and pattern.search(_args_blob(args)):
            return True
    # write_file emptying an existing file is treated as a delete in
    # the caller; here we flag the empty-content case.
    return False

def always_confirm_required(tool_name: str, args: dict[str, Any]) -> tuple[bool, str | None] :
    """Return (True, reason) if the call must prompt the user regardless
    of mode, else (False, None).

    Note: for ``run_bash`` this only needs to catch cases NOT already
    hard-blocked by the shell policy (layer 1); anything on
    ``SHELL_DENYLIST_BINARIES`` / ``SHELL_DENYLIST_PATTERNS`` never
    reaches this function at all.
    """

    if tool_name in ALWAYS_CONFIRM_TOOLS:
        return True, f"{tool_name} always requires confirmation"
    
    for name, pattern, reason in ALWAYS_CONFIRM_ARG_PATTERNS:
        if name == tool_name and pattern.search(_args_blob(args)):
            return True, reason
    
    return False, None


def _args_blob(args: dict[str, Any]) -> str:
    import json
    try:
        return json.dumps(args, ensure_ascii=True)
    except (TypeError, ValueError):
        return str(args)    


    