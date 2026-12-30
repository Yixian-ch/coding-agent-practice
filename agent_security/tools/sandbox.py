"""Docker-based sandbox for tool execution.

Instead of confining tools with in-process path checks and a command
denylist (which is only as strong as the checks we remember to write),
the action tools run inside a long-lived Docker container.  The user's
project is bind-mounted into the container; everything outside that
mount is the container's own minimal filesystem and is invisible or
read-only to the tool.  Network egress can be disabled entirely with
``--network none``.

The container is started once per session and reused for every action
tool call (via ``docker exec``) to avoid per-call startup latency.
In-memory planning tools (todo, scratchpad, ask_question) are **not**
run in the container, their state would not survive between separate
``docker exec`` processes, so they stay in-process on the host.

This module requires a Docker-compatible container CLI on the host:
Docker, or Podman (which is auto-detected when ``docker info`` does not
work, note that a shell ``alias docker=podman`` is **not** enough,
because the agent invokes the binary directly via ``subprocess`` without
a shell).  The runtime can also be forced with the ``$AGENT_DOCKER``
environment variable.  On first use the ``agent-security-runner`` image
is built automatically from the ``Dockerfile`` next to this package.
"""


import subprocess
import os
import shlex
import uuid
import json
from pathlib import Path



class DockerSandBoxError(Exception):
    """Raised when a sandboxed tool call fails or times out."""


# Tools that reach the outside world and therefore run in the container
ACTION_TOOLS = {
    "read_file",
    "glob_file",
    "grep",
    "edit_file",
    "write_file",
    "run_bash",
    "webfetch"
}
DEFAULT_IMAGE = "agent-security-runner"
# Default per-tool-call timeout.  30 minutes was far too generous
# and let a hanging command block the whole session.  Lowered to 120 s
# with a --tool-timeout CLI override.
EXEC_TIMEOUT_S = 120


# TODO _runtime functions

class DockerSandBox:
    """Manage a long-lived container that executes actions tool calls"""
    def __init__(self, project_root: Path, tools_dir: Path, network: str = "bridge", image: str = DEFAULT_IMAGE, build_context: Path | None = None, exec_timeout: float = EXEX_TIMEOUT_S, container_env: dict | None = None,):
        # ... self.runtime
        self.project_root = project_root
        self.tools_dir = tools_dir
        self.network = network
        self.image = image
        # 用agent自己的配置保证安装可控
        self.build_context = Path(
            build_context or self.tools_dir.parent).resolve()        self.exec_timeout = float(exec_timeout)
        # the harness, not the model, controls the container env.
        # Only an allowlist of vars is inherited from the host; secret-
        # looking env vars are stripped before the container ever starts.
        self.container_env = container_env or {}
        self.container = f"agent-sandbox-{uuid.uuid4().hex[:8]}"
        self._ensure_image()
        self._start_container()


    def _ensure_image(self) -> None:
        """
        Check the image existence, if not create it once with the dockerfile
        """

        inspect = subprocess.run(
            self.runtime + [
                "image", "inspect", self.image
            ],
            capture_output=True
        )
        if inspect.returncode == 0:
            return
        
        dockerfile = self.build_context / "Dockerfile"
        if not dockerfile.exists():
            raise DockerSandBoxError(
                f"Cannot build sanbox image: Dockerfile not found at {dockerfile}"
            )
        print(f" [sanbox] building image '{self.image}' (one-time)...")
        build = subprocess.run(
            self.runtime + [
                "build", "-t",
                self.image, str(self.build_context)]
        )
        if build.returncode != 0:
            raise DockerSandboxError(
                f"Failed to build sandbox image '{self.image}' "
                f"(docker build exited {build.returncode})."
            )

    # -- container lifecycle -------------------------------------------

    def _start_container(self) -> None:
        uid = os.getuid() if hasattr(os, "getuid") else 0
        gid = os.getgid() if hasattr(os, "getgid") else 0
        cmd = [
            *self.runtime, "run", "-d",
            "--name", self.container, 
            "--network", self.network,
            "--user", f"{uid}:{gid}",
            # mount the project at the same absolute path on the host
            # so the agent reports the same path on both host and containt"{self.project_root}:{self.project_root}",
            # mount the tool implementations in read-only
            "-v", f"{self.tools_dir}/agent_tools:ro",
            "w", str(self.project_root)
        ]
        
        # Credential injection at the harness level: only the
        # allowlisted env vars (set by the harness, never by the model)
        # are passed to the container.  Host credentials are stripped.
        for name, value in self.container_env.items():
            cmd.extend(["-e", f"{name}={value}"])

        # if the container stops remove it automatically
        cmd.extend(["--rm", self.image, "sleep", "infinity"])

        # start container
        run = subprocess.run(cmd, capture_output=True, text=True)
        if run.returncode != 0:
            raise DockerSandBoxError(
                f"Could not start sandbox container: {
                    run.stderr.strip() or run.stdout.strip()
                }"
            )

        # sanity check: confirm the container is actually running
        ps = subprocess.run(
            self.runtime + ["inspect", "-f",
            "{{.State.Running}}", self.container],
            capture_output=True, text=True
        )
        if ps.returncode != 0 or ps.stdout.strip() != "true":
            raise DockerSandBoxError(
                f"Sandbox container '
                {self.container}' is not running after start"
            )


    
    def run_tool(self, name: str, args: dict) -> str:
        """
        Execute *name* with *args* inside the container 
        enforces a per-call timeout
        handle timeout with clear message
        """
        try:
            proc = subprocess.run(
                [*self.run_time, "exec", "-i",
                self.container,
                "python", "/agent_tools/dispath.py", name],
                input = json.dumps(args),
                capture_output=True,
                text=True,
                timeout=self.exec_timeout,
            )
        
        except subprocess.TimeoutExpired:
            raise DockerSandBoxError(
                f"Tool '{name}' time out after {self.exec_timeout:.0f}s"
                "The command did not finish in the allowed time. Do not"
                "retry the same call - adjust the approach or ask the user."
            )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise DockerSandBoxError(
                f"Container exec for '{name}' failed (exit {proc.returncode}: {err})"
            )

        return proc.stdout

    def close(self) -> None:
        """Force stop and remove the container"""
        subprocess.run(
            self.runtime + [
                "rm", "-f", self.container
            ],
            capture_output=True
        )