# Codex development setup

Open the BIRGE checkout as a local Codex project. Review `.codex/config.toml` and trust this checkout when Codex prompts. Start a new chat from this directory so Codex discovers the repository skills and project config. These launchers target Windows with Python 3.12, Node 20+ and Microsoft Edge.

| Tool | What is configured |
| --- | --- |
| Ponytail | Repository skill. Full is upstream's default. `AGENTS.md` calls for it on coding tasks. |
| Serena | Enabled for read-only symbol and reference lookup in Python and JavaScript. Logs and caches live under `.dev-deps/` and ignored parts of `.serena/`. |
| Context7 | Opt-in hosted MCP, restricted to public library discovery and documentation queries. Anonymous requests can be rate limited. |
| Project Memory | Repository skill with selectively loaded, Git-reviewable project documents. |
| UI/UX Pro Max | Repository skill generated from the official Codex template with its local search scripts and data. Follow BIRGE's design system when applying the results. |
| Frontend Design | Repository skill with its upstream license. |
| Playwright MCP | Opt-in, headless Edge with a fresh browser context and loopback allowlist for BIRGE on port 8000. Use only synthetic accounts and data. |

For a CLI session that needs a specific server, start one of these from the repository root:

```powershell
codex -c mcp_servers.context7.enabled=true
codex -c mcp_servers.playwright.enabled=true
```

In desktop Codex, set `enabled = true` under the desired server in the project config and start a new chat. Restore `false` after the work. If a local BIRGE launch uses a different port, set the loopback origins in `.codex/stdio_mcp.py` for that port. Playwright's origin list limits ordinary browser requests and has redirect limitations. Keep the session on the test instance.

## Recreate local runtimes on another Windows checkout

Use an existing Node installation with npm and a Python 3.12 interpreter. The four skills are part of this setup's repository files. All installed runtime files belong under the ignored `.dev-deps/` directory.

```powershell
python -m venv .dev-deps/bootstrap
.dev-deps/bootstrap/Scripts/python.exe -m pip install uv==0.13.13
git clone https://github.com/oraios/serena.git .dev-deps/serena-source
git -C .dev-deps/serena-source checkout --detach ea2578fd3a9e4c6e4ecd6ecabca5b303a5621950

$birgeRoot = (Get-Location).Path
$env:UV_PROJECT_ENVIRONMENT = Join-Path $birgeRoot '.dev-deps/serena'
$env:UV_CACHE_DIR = Join-Path $birgeRoot '.dev-deps/uv-cache'
$env:UV_TOOL_DIR = Join-Path $birgeRoot '.dev-deps/uv-tools'
.dev-deps/bootstrap/Scripts/uv.exe --system-certs sync --project .dev-deps/serena-source --locked --no-dev --no-editable --python 3.12 --no-python-downloads

$env:Path = "$(Join-Path $birgeRoot '.dev-deps/bootstrap/Scripts');$env:Path"
$env:SERENA_HOME = Join-Path $birgeRoot '.dev-deps/serena-home'
$env:SERENA_USAGE_REPORTING = 'false'
$env:NPM_CONFIG_CACHE = Join-Path $birgeRoot '.dev-deps/npm-cache'
$env:NPM_CONFIG_IGNORE_SCRIPTS = 'true'
$env:PYTHON_DOTENV_DISABLED = '1'
.dev-deps/serena/Scripts/serena.exe project index .

npm install --prefix .dev-deps/playwright --no-save --ignore-scripts @playwright/mcp@0.0.86
```

Run the setup commands in a dedicated PowerShell window and close it afterward to discard the environment settings. Serena's launcher uses the warmed language-server caches offline. Re-run the index step if the caches are removed. Playwright uses installed Edge. No browser extension or existing profile is needed.

## Reviewed sources

- [Ponytail skill and Codex hooks](https://github.com/DietrichGebert/ponytail/tree/ebd8654c2c627f721eb8f9c0d1bd4090a29f9e10)
- [Serena launcher, configuration and lockfile](https://github.com/oraios/serena/tree/ea2578fd3a9e4c6e4ecd6ecabca5b303a5621950)
- [Context7 server and API client](https://github.com/upstash/context7/tree/fc8cf8b2331e83072a0562f3a4854ba57a027170)
- [Project Memory skill](https://github.com/ImMIGUMIN/project-memory-for-codex/tree/b5cefe6df7f1c74d39be993cade4900017db8aa3)
- [UI/UX Pro Max Codex template and local search](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/b423bd51c526f17ba85c9f1f68a9d67e3be98c70)
- [Frontend Design skill](https://github.com/anthropics/skills/tree/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/frontend-design)
- [Playwright MCP 0.0.86 launcher](https://github.com/microsoft/playwright-mcp/tree/2337aff0213d28db41d3e3daf48cee19b3d0bd82) and [its Playwright implementation](https://github.com/microsoft/playwright/tree/8124fc39233c4c349b9dbebd4abc4103738eae81/packages/playwright-core/src/tools/mcp)
