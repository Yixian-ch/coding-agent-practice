import subprocess
import os
import uuid
import json
from pathlib import Path



class DockerSandBoxError(Exception):
    """Raised when a sandboxed tool call fails or times out."""


class DockerSandBox:
    """Manage a long-lived container that executes actions tool calls"""
    def __init__(self, project_root: Path, tools_root: Path, network: str = "bridge", image: str = DEFAULT_IMAGE, build_context: Path | None = None, exec_timeout: float = EXEX_TIMEOUT_S, container_env: dict | None = None,):
        # ... self.runtime
        self.project_root = project_root
        self.tools_dir = tools_dir
        self.network = network
        self.image = image
        self.build_context = build_context
        self.exec_timeout = exec_timeout
        self.container_env = container_env or {}
        self.container = f"agent-sandbox-{uuid.uuid4().hex[:8]}"
        self._ensure_image()
        self._start_container()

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

        for name, value in self.container_env.items():
            cmd.extend(["-e", f"{name}={value}"])
        cmd.extend(["--rm", self.image, "sleep", "infinity"])


    
    def run_tool(self, name: str, args: dict) -> str:
        """
        Execute a tool with args inside the container 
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