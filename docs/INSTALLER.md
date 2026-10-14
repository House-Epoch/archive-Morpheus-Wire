# Morpheus Wire — Windows installer

An experimental, unsigned NSIS installer that runs on a clean Windows 10/11 x64 machine with nothing
else installed.

## Build

```bash
cd apps/morpheus-studio
npm run build:exe
```

Produces `apps/morpheus-studio/release/Morpheus-Wire-Setup-<version>.exe`.

`build:exe` builds the UI (`dist/`, including the launch splash `splash.html`), prepares the bundled
runtime on first use, and packages everything with electron-builder. Before the installer is made,
`scripts/build-exe.mjs` reads the packaged `app.asar` the way Electron does (its `package.json`, main
script and both pages) and stops the build if any of it is unreadable: an unreadable `app.asar` makes
Electron start its default app instead of the studio.

| Step | Script | Output (git-ignored) |
|---|---|---|
| Bundled runtime | `npm run build:runtime` → `scripts/prepare_runtime.py` | `build/runtime/python` (CPython + `requirements.txt` packages, import-checked), `build/runtime/bin` (ffmpeg, ffprobe) |
| Brand art | `npm run build:brand` → `scripts/brand/render-brand.cjs` + `compose_brand.py` | `installer/icon.ico`, `installer/*.bmp` (committed) |

`prepare_runtime.py` copies the base installation of the interpreter running it (override with
`--python`), and FFmpeg from the `ffmpeg` on PATH (override with `--ffmpeg-dir`). Delete
`build/runtime` to rebuild it.

## What the installer does

- Assisted NSIS wizard in the brand's night palette on every page: welcome, install for me / all
  users, folder, progress, finish ("Run Morpheus Wire"), and the same for the uninstaller. Text is
  only white, light gray, faded gray or light purple. `installer/installer.nsh` colors Modern UI's own
  pages and runs a dark pass on each page electron-builder declares (it un-themes check boxes, radio
  buttons and group boxes, which otherwise ignore custom colors). Per-user install by default, no
  admin needed.
- Desktop and Start-menu shortcuts named **Morpheus Wire**, with the Morpheus Wire icon.
- Ships `resources/python` (the engine's interpreter and packages) and `resources/bin`
  (ffmpeg, ffprobe). The app puts `resources/bin` on PATH and prefers `resources/python`
  (`electron/engine.cjs` → `findPython`), so no system Python or FFmpeg is needed.
- Model and media CLIs are installed and signed in from **Settings → Models** (one click each). CLIs
  that install through npm (Codex, Higgsfield, Gemini) install Node.js LTS with winget first when it
  is missing.
- Uninstall keeps projects (`Documents\Morpheus Projects`) and settings (`~/.morpheuswire`).

## First run: guided tour and the Harbor Light demo

The first time the studio opens on a computer, a guided tour offers itself (skip it with "Not now").
It spotlights one part of the studio at a time and drives the real screens: connecting a model CLI
and its browser sign-in (Settings → Models), choosing the model, connecting Higgsfield and reading
the credits, starting a project, then Harbor Light — a finished 10-second demo film — to show how to
talk to the director, how to ask for changes, and what the Project (graph and its eye filters),
World, Media and Video tabs show. The small red **?** at the bottom left replays it at any time.

The demo ships inside the installer (`resources/demo/harbor_light`) and is copied into the projects
folder (`Morpheus Projects\harbor_light_demo`) the first time the tour needs it. It is prepared at
build time from a finished project by `pipeline/demo_project.py prepare`: working leftovers are
dropped, it gets its own project identity and the name "Harbor Light", its director conversation is
the curated one in `pipeline/demo/harbor_light_chat.jsonl`, and absolute paths become a placeholder
that `install` fills with the person's folder. `build:exe` prepares it when `build/demo` is missing,
from `MORPHEUS_DEMO_SOURCE` (default `projects/routing_verify_harbor_light_hfmszqpr`); without a
source the installer is built without the demo and the tour skips those steps.

## Restart

**File → Restart Morpheus Wire** (Ctrl+Shift+R) is a clean restart: it stops every process the
studio started (running pipeline stages, engine and model CLI calls, a pending Higgsfield sign-in),
reloads PATH from Windows so tools installed or updated from Settings during the session are found,
and relaunches the app.

## Launch

The app opens a frameless splash with the animated Morpheus Wire mark while the studio loads behind
it (`electron/main.cjs` → `createSplash`, at least 2.6 s), then fades into the studio window.

The build is unsigned: Windows SmartScreen shows "Windows protected your PC". Choose **More info →
Run anyway**.
