# Morpheus Studio Local App Shell

This app supports two local development modes:

- Electron shell mode for desktop packaging and IPC validation
- Browser cloud-parity mode for exercising the same gateway route surface the deployed web app uses

## Architecture

- `Electron main` owns project listing, project creation, and local backend startup.
- `React + Vite` is the Morpheus workspace UI.
- `Python server.py` remains the active project-scoped pipeline backend.

## Current Foundation

The shell now supports:

- listing local ScreenWire projects from `../../projects`
- creating a new project through `create_project.py`
- selecting a project and starting `server.py` with the correct `PROJECT_DIR`
- exposing those desktop actions to the renderer through `window.screenwire`

## Development

1. Install frontend dependencies:

```bash
cd apps/morpheus-studio
npm install
```

2. Start the local desktop app:

```bash
npm run dev
```

This runs:

- Vite dev server on `http://127.0.0.1:5173`
- Electron shell

The Python backend is started by Electron only after a project is selected.

## Cloud-Parity Browser Development

To mirror the deployed Supabase-backed routing model locally, run:

```bash
cd apps/morpheus-studio
npm run dev:cloud
```

This starts:

- Vite on `http://127.0.0.1:5173`
- `web_gateway.py` on `http://127.0.0.1:8000`

Vite proxies `/auth`, `/bridge`, `/api`, `/runtime`, `/health`, and `/ready`
to the gateway. That keeps the browser on the Vite origin while exercising the
same same-origin route layout production uses.

## Local Smoke Harness

The app includes a hidden Electron smoke run that exercises the real UI flow:

- create project from the home screen
- open onboarding
- upload a source file
- set media style and frame budget
- submit onboarding
- verify backend workspace hydration
- verify the spawned pipeline worker does not immediately fail

Run it with:

```bash
cd apps/morpheus-studio
npm run smoke:local -- \
  --seed "/absolute/path/to/source.md" \
  --frame-budget 30 \
  --media-style live_retro_grain
```

Artifacts:

- report: `apps/morpheus-studio/smoke/last-run.json`
- screenshots: `apps/morpheus-studio/smoke/artifacts/`

## Next Integration Slices

1. Expand cloud-parity Playwright coverage beyond create/open/save to full timeline and export flows
2. Keep Electron packaging validation separate from browser gateway parity tests
3. Continue removing user-facing language that implies desktop-only orchestration
4. Introduce approval gates for skeleton, entities, storyboard, timeline, and video
5. Make Morpheus chat issue graph-aware read/write commands with focus context
