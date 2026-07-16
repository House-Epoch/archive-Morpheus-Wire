# Agent Workflow Rules

## Architecture Snapshot

- `docs/Architectural_Report.md` is the mandatory stable entrypoint for the repo snapshot.
- After major code changes or architectural decisions, run `powershell -ExecutionPolicy Bypass -File scripts\Update-ArchitecturalReport.ps1` on Windows or `bash docs/Architecture/run_architecture_reports.sh` on Linux/macOS. The PowerShell entrypoint delegates to the maintained batch generator.
- The refreshed snapshot must include codebase context and instruction material such as `docs/AGENT_READ_HERE_FIRST/`.
- The snapshot must exclude `.env`, `.env.*`, secrets, generated runtime artifacts, media outputs, and other non-codebase representative files.

## Scope Expectations

- Treat the architecture report refresh as part of completing substantial repo work.
- Keep `docs/AGENT_READ_HERE_FIRST/README.md` and `docs/Architecture/README.md` aligned with this rule whenever the workflow changes.
