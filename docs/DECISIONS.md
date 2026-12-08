# Decisions

## Scope AI tooling to this checkout

Use the repository's Codex configuration and skills directory. Keep installed runtimes in ignored development storage. This avoids global behavior changes and new application dependencies.

## Use Ponytail as a skill

The upstream skill defaults to full mode. Load it on coding tasks through `AGENTS.md`. Skipping the plugin lifecycle hooks keeps prompt processing and session state out of the setup.

## Use Git as the project memory

Keep stable facts and decisions in short Markdown files and rewrite status as it changes. Use Serena for code navigation. The documentation remains reviewable across sessions and avoidable on tasks that need less context.
