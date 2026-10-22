# Phase 0 result — local shell and editor baseline

Date: 2026-10-22 (America/Phoenix)  
Status: **INCOMPLETE — Phase 0 acceptance is not met**  
Worktree: `D:\Luna Portal\Repos\Morpheus\Morpheuswire\morpheuswire-local-r0-recovery`  
Operation: `morpheus-local-rebuild-build-20261021-r2`  
Branch / HEAD: `codex/morpheus-local-rebuild-r0-20261021` / `edf6cda24534339607fe3bac3a36d067bf6a66f9`

## Scope and instruction

Read the Business `AGENTS.md`, [North Star](../../brain/North%20Star.md), `PLAN.md`, `PLAN_VERIFY.md`, and `R0_CONTRACT_RESULT.md`. The task packet contains the independent R0 PASS receipt. No Luna or Personal instructions/context were read.

Exact Phase 0 text from `PLAN.md`:

> Work: pull Story Atom and Morpheus Wire umbrellas on NK-Onyx; branch morpheuswire-local-electron; keep Electron shell and multi-track editor; tear out pipeline/storyatom and old MW internals.  
> Test: app boots on the dev host with shell and editor; no old pipeline imports remain.  
> Output: clean branch, build passes, search for old modules returns 0.

No source implementation edits were made during this continuation. The Story Atom runtime and old MW internals were not removed or replaced. There are 158 matching import/search lines across 39 files in the audited executable paths. The full output is in `docs/local-rebuild/evidence/phase0/storyatom_search.txt`. PLAN Phase 0 gives no exception for retaining these imports; none is claimed. The prior result's claim that planning files were unavailable is withdrawn.

The Electron shell and `Showcase.tsx` Video/multi-track editor remain present. Headless Edge rendered the Vite app through its local-dev IPC bridge, opened an existing project, selected Video, and captured the timeline rows. This proves the browser dev-host rendering only. The Electron process was attempted with `VITE_DEV_SERVER_URL=http://127.0.0.1:5173`; an IPC handler logged `Local engine command failed (exit code 1)` while fetching Higgsfield account status. Therefore Electron startup is not accepted as successful.

## Baseline preservation

At final readback, HEAD remained `edf6cda24534339607fe3bac3a36d067bf6a66f9`; staged diff was empty (`git diff --cached --quiet`, exit 0). Existing tracked changes and four untracked top-level paths were preserved.

Tracked dirty files at final readback:

- `apps/morpheus-studio/electron/local-projects.cjs`
- `apps/morpheus-studio/electron/studio-channels.cjs`
- `apps/morpheus-studio/package.json`
- `apps/morpheus-studio/src/app-globals.d.ts`
- `apps/morpheus-studio/src/components/studio/ProjectGraph.tsx`
- `apps/morpheus-studio/src/components/studio/SettingsPage.tsx`
- `apps/morpheus-studio/src/components/studio/projectGraph.css`
- `core/local_workspace_registry.py`
- `pipeline/directing/story_context.py`
- `pipeline/storyatom/v15_graph.py`
- `skills/AGENT.md`
- `tests/test_director_chat.py`

Pre-existing untracked paths preserved: `contracts/`, `docs/local-rebuild/`, `graphify-out/`, and `tests/test_local_mcp_contract_runtime.py`.

`git diff --stat`: 12 files changed, 57 insertions(+), 22 deletions(-). No commit, push, deployment, or paid call occurred. Source files above were already dirty at continuation start; this worker did not modify them.

## Commands and observed results

- `python -B -m pytest -q` (repository root): exit 0; **645 passed, 5 skipped in 62.55s**.
- `npm test -- --reporter=dot` (`apps/morpheus-studio`): exit 0; **11 test files, 62 tests passed**.
- `npx tsc -b tsconfig.app.json`: exit 0.
- `npx tsc -b tsconfig.node.json`: exit 0.
- `npm run build` (`apps/morpheus-studio`): exit 0; `tsc -b` passed; Vite transformed 1,753 modules and reported `✓ built in 1.69s`.
- Dev host: `npm run dev:web -- --port 5173 --strictPort`; URL `http://127.0.0.1:5173/`. Headless Edge/CDP evidence is in `dom-capture.json`, `editor-dom.json`, `editor-navigation.json`, `shell.png`, and `editor.png`. The editor DOM query found one workspace shell, Video selected, and two timeline rows (`V1` plus its five clips; tick labels in the first row).
- Electron: `$env:VITE_DEV_SERVER_URL='http://127.0.0.1:5173'; node node_modules/electron/cli.js .` (`apps/morpheus-studio`). Electron processes started, then were stopped. The captured log reports `Error occurred in handler for 'adapters:higgsfieldAccount': Error: Local engine command failed (exit code 1).` Electron boot is therefore **not verified**.
- Search: `rg -n -i 'from pipeline\.storyatom|import pipeline\.storyatom|pipeline/storyatom|import storyatom|from storyatom' apps/morpheus-studio/src apps/morpheus-studio/electron core cli mcp pipeline --glob '!**/*.test.*' --glob '!**/node_modules/**'`. Result: **158 lines across 39 files**, not zero.

The Vite, Electron, and task-created Edge processes were stopped; no task process remains listening on 127.0.0.1:5173.

## Evidence files

Each path below is relative to the worktree. Hashes are SHA-256; sizes are bytes. `edge-shell.log`, `shell-dom.html`, and the two TypeScript logs are empty command-output files (their exit/output evidence is recorded above). The pre-existing `launch.json` and `vite-response.json` are retained as received.

| Path | Size | SHA-256 |
|---|---:|---|
| `docs/local-rebuild/evidence/phase0/capture.cjs` | 3029 | `756534fbcc9713155175beee110ed2e8df072883bb8d0a56173f18ef232f48f7` |
| `docs/local-rebuild/evidence/phase0/dom-capture.json` | 852 | `5d32d2a206e0a0fdad9a83fa0f3adfa2ccb486ac472b63ca773de7c1123174f5` |
| `docs/local-rebuild/evidence/phase0/edge-shell.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `docs/local-rebuild/evidence/phase0/editor-dom.json` | 358 | `81a72ab19be75a77c98e303cae7dfd6548e51a1c73d5765ebd454cb57bc6994f` |
| `docs/local-rebuild/evidence/phase0/editor-navigation.json` | 297 | `8387dd878014d3616259c16598a357561bfb9dd0fae6acba961750c620f2d6b2` |
| `docs/local-rebuild/evidence/phase0/editor.png` | 313271 | `fb27c40e41398cb67fe744c4be667fcff267ab676c711275add85555b0cac0e9` |
| `docs/local-rebuild/evidence/phase0/electron-launch.log` | 2660 | `7ce20f3d60f46a1382c751ca00f8997811fe33dbedc3d29f9afe93ca0a59ea54` |
| `docs/local-rebuild/evidence/phase0/launch.json` | 1109 | `41b6a7960a89baac3653e89fb6e503ab3107929438fc3ce35b0d1af4a522c361` |
| `docs/local-rebuild/evidence/phase0/npm-test.log` | 6046 | `1a058d17b7055489314ffc6203d73b93cd7bf441f9651579f0a4cfb84608ed25` |
| `docs/local-rebuild/evidence/phase0/production-build.log` | 3394 | `ec6e3b505856cfde3c712e8adb558bea8b09c259b6e2e20263568b00773c7edf` |
| `docs/local-rebuild/evidence/phase0/python-pytest.log` | 1708 | `7fd32c9ab2f45b1676b33cb60522ed253fc7b7996a1ed6ef354534199d6b0887` |
| `docs/local-rebuild/evidence/phase0/shell-buttons.json` | 1721 | `e37af9752475c1dd841b202924fbc1c7856b7635d646dc03b9e767f01e3b2971` |
| `docs/local-rebuild/evidence/phase0/shell-dom.html` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `docs/local-rebuild/evidence/phase0/shell.png` | 368567 | `14ac6b97b9782cc880b381ec13b912a7f9cfdcfe6021fe7ece1fa433effaeadd` |
| `docs/local-rebuild/evidence/phase0/storyatom_search.txt` | 34406 | `7b52e2b739167085a490faaff79d707b35b01e2959bab12005bf7b8e00dcb71f` |
| `docs/local-rebuild/evidence/phase0/tsc-app.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `docs/local-rebuild/evidence/phase0/tsc-node.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `docs/local-rebuild/evidence/phase0/vite-response.json` | 13783 | `c6972337de5ec5b2828b429a4d85fc6d9ded327968d95a5dac629f64bbe689b7` |
| `docs/local-rebuild/evidence/phase0/vite.stderr.log` | 192 | `31268753892853abc32ea1862c718e2d5bf63d563acba1ef293d63cb70c7e59d` |
| `docs/local-rebuild/evidence/phase0/vite.stdout.log` | 177 | `5d4f9e6598d190fcc60846449dbee7d0895e40c9baaed6e5b52246aa6cc24f5b` |

## Process cleanup note

Vite, Electron, and the dedicated Edge browser processes are stopped; port 5173 has no listener. The Edge runs created browser-profile cache directories under `docs/local-rebuild/evidence/phase0/edge-profile/` and `edge-profile-2/` (1,313 files / 510,054,098 bytes and 795 files / 60,678,780 bytes). Recursive removal was rejected by the execution policy, so these non-evidence cache directories remain. They were not read or included in the evidence file hash table.
