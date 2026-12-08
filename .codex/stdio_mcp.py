"""Launch BIRGE's local MCP servers with a small, credential-free environment."""

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".dev-deps"
KEEP_ENV = {
    "APPDATA", "COMSPEC", "LOCALAPPDATA", "PATH", "PATHEXT", "PROGRAMDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE", "SYSTEMROOT",
    "TEMP", "TMP", "USERPROFILE", "WINDIR",
}


def main(server):
    env = {key: value for key, value in os.environ.items() if key.upper() in KEEP_ENV}
    if server == "serena":
        env["PATH"] = os.pathsep.join((
            str(TOOLS / "node-tools"),
            str(TOOLS / "bootstrap" / "Scripts"),
            env.get("PATH", ""),
        ))
        env["SERENA_HOME"] = str(TOOLS / "serena-home")
        env["SERENA_USAGE_REPORTING"] = "false"
        env["UV_CACHE_DIR"] = str(TOOLS / "uv-cache")
        env["UV_TOOL_DIR"] = str(TOOLS / "uv-tools")
        env["UV_OFFLINE"] = "1"
        env["NPM_CONFIG_OFFLINE"] = "true"
        env["NPM_CONFIG_IGNORE_SCRIPTS"] = "true"
        env["NPM_CONFIG_CACHE"] = str(TOOLS / "npm-cache")
        env["NPM_CONFIG_USERCONFIG"] = str(TOOLS / "empty.npmrc")
        env["PYTHON_DOTENV_DISABLED"] = "1"
        command = [
            str(TOOLS / "serena" / "Scripts" / "serena.exe"), "start-mcp-server",
            "--project", str(ROOT), "--context", "codex",
            "--agent-interface", "tools",
            "--enable-web-dashboard", "false", "--enable-gui-log-window", "false",
            "--log-level", "WARNING",
        ]
    elif server == "playwright":
        command = [
            "node", str(TOOLS / "playwright" / "node_modules" / "@playwright" / "mcp" / "cli.js"),
            "--browser", "msedge", "--headless", "--isolated", "--sandbox",
            "--allowed-origins", "http://127.0.0.1:8000;http://localhost:8000",
            "--block-service-workers", "--codegen", "none", "--output-dir", str(ROOT / ".qa"),
        ]
    else:
        raise SystemExit(f"Unknown MCP server: {server}")
    return subprocess.call(command, cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
