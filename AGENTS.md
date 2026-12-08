# Working on BIRGE

Start with [project context](docs/PROJECT_CONTEXT.md) and [current state](docs/CURRENT_STATE.md). Read [architecture](docs/ARCHITECTURE.md) for API, data and integration work, [decisions](docs/DECISIONS.md) for rationale, and [the design system](DESIGN_SYSTEM.md) for interface work. Open the relevant document or source section only.

- **Coding:** Use `$ponytail` in full mode. Make the smallest complete change, reuse existing code, and preserve validation, authorization, accessibility and error handling. Use Serena's symbol and reference tools for Python and JavaScript. Fall back to targeted `rg` and short reads where semantic coverage is missing.
- **External docs:** Use Context7 only for a version-specific question that requires external documentation. Send public package names, versions and minimal queries. Keep BIRGE source, configuration, credentials and student data local.
- **UI work:** Use `$ui-ux-pro-max` for UX decisions and `$frontend-design` for frontend design or implementation. Use both when the task needs both. The BIRGE design system governs shared patterns and styling.
- **Browser checks:** Enable Playwright MCP when browser behavior or layout needs verification. Use isolated sessions on loopback and synthetic accounts. See [tool setup](docs/AI_TOOLING.md) for activation and verification.
- **Memory:** Use `$codex-project-memory` when initializing, reconciling or compacting memory. After meaningful verified changes, update only the affected documents. Replace stale statements, keep each memory file under 400 words, and use Git for history. Write down plans as plans.

Use the existing checks in the README. The default pytest fixtures use temporary SQLite when `TEST_DATABASE_URL` is unset. Explicitly verify any alternative database is disposable before running tests or migrations. Keep tooling out of runtime dependencies and preserve server-side auth and ownership checks.
