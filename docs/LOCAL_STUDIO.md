# Local Morpheus Studio

The maintained desktop/local development path is the Electron/Vite Studio. It
uses project folders under the repository's `projects/` directory (or the
configured local projects directory) and the SQLite workspace catalog at
`~/.morpheuswire/local_workspace.sqlite3`.

Start it without Supabase or gateway credentials:

```powershell
bin\local-dev.ps1 -Mode studio -OpenBrowser
```

The browser fallback uses the same local IPC transport at `/local-dev-ipc`.
Project creation, workspace reads, Story Atom outline state, and local stage
state must remain usable when `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and
`SUPABASE_SERVICE_ROLE_KEY` are unset.

Higgsfield and remote LLM CLIs remain separate, explicit provider integrations.
They are not required for local project CRUD and are not invoked by Studio
startup. Media submission still requires its existing authorization and fresh
provider estimate gates.

The legacy Python gateway/worker and related Supabase-backed modules remain
outside this local Studio path because they contain mixed hosted functionality;
they are not used by `-Mode studio`.
