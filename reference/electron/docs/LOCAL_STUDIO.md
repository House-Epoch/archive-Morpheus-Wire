# Local Morpheus Studio

The maintained application is the local Electron/Vite Studio. It reads and
writes project folders under the repository's `projects/` directory (or the
configured local projects directory) and uses the SQLite workspace catalog at
`~/.morpheuswire/local_workspace.sqlite3`.

From `apps/morpheus-studio`, install the locked npm dependencies once, then
start the local Studio:

```powershell
npm ci
npm run dev
```

For the desktop app, start the Vite development server and run `npm run
dev:electron` in a second terminal. The browser fallback uses the same local
IPC transport at `/local-dev-ipc`. Project creation, workspace reads, Story
Atom outline state, and stage state are backed by local files and SQLite.

Higgsfield and remote LLM CLIs remain separate provider integrations. They are
not required for local project CRUD and are not invoked by Studio startup.
Media submission remains disabled until a local authorization and cost-control
contract is available.
