# MISSION: Gut Morpheus Local Electron Shell, Embed Cloud Studio Submodule & Wire CLI-Route

You are an autonomous systems integration agent executing **PLAN-006** (`D:\Luna Portal\Business\Projects\MorpheusWire\Plans\PLAN-006-Electron-Cloud-Studio-Submodule.md`) and **TASK-217** (`D:\Luna Portal\Business\Projects\MorpheusWire\Tasks\TASK-217-electron-cloud-studio-submodule.md`).

---

## 1. OBJECTIVE & ARCHITECTURE

The legacy `House-Epoch/morpheuswire-local-electron` desktop application has fallen behind the active Morpheus Wire Cloud Studio. Your objective today is to:
1. Clone `House-Epoch/morpheuswire-local-electron` into `D:\Luna Portal\Business\Projects\MorpheusWire\repos\morpheuswire-local-electron`.
2. **Gut the legacy frontend and outdated mock CLI shell** from `morpheuswire-local-electron`.
3. **Embed `House-Epoch/morpheuswire-homepage`** (PR #8 / Cloud Studio) as a native Git submodule at `submodules/cloud-studio`.
4. **Wrap the Cloud Studio inside Electron**:
   - Electron main process boots the embedded Studio Express server (`:3911`) and serves the Vite UI (`:5911` dev / static build).
   - Electron opens a native BrowserWindow to `http://localhost:5911/#/studio`.
5. **Implement the Dual-Engine Execution Routing via `cli-route` (`House-Epoch/cli-route`)**:
   - **Time Graph Build Step (MANDATORY DEFAULT):** Always routes through the **Cloud API** (`storyatom-cloud-mcp` / OpenAI API via `startPregraph`).
   - **Chat Reasoning & Downstream Media Operations (USER CHOICE):** Switchable between **Cloud API** and **Local CLI / Higgsfield CLI** via `cli-route`.

---

## 2. STEP-BY-STEP EXECUTION PLAYBOOK

### Step 1: Clone & Branch
```bash
cd "D:\Luna Portal\Business\Projects\MorpheusWire\repos"
gh repo clone House-Epoch/morpheuswire-local-electron
cd morpheuswire-local-electron
git switch -c feat/TASK-217-embed-cloud-studio-submodule
```

### Step 2: Gut Legacy Shell & Add Submodule
1. Inspect the repo structure. Remove obsolete internal UI folders and outdated CLI mocks. Keep native Electron wrapper dependencies (`electron`, electron builder config, native window helpers).
2. Add the active Cloud Studio as a Git submodule:
```bash
git submodule add https://github.com/House-Epoch/morpheuswire-homepage.git submodules/cloud-studio
git submodule update --init --recursive
```

### Step 3: Electron Main Process Wiring
Inside `electron/main.cjs` (or `main.ts`):
1. **Spawn Studio API Server:** Launch `node submodules/cloud-studio/studio/server.mjs` with `STUDIO_PORT=3911`, `FILE_DIR=.data-loop`, `STUDIO_STORE=file`. Wait for `/studio-api/health` to respond.
2. **Serve / Load Frontend:** Load `http://localhost:5911/#/studio` (or Vite preview/build).
3. **Native Window Setup:** Configure BrowserWindow (1440x900 minimum, dark theme background `#0b0f19`, webPreferences: `nodeIntegration: false`, `contextIsolation: true`, `preload: path.join(__dirname, 'preload.cjs')`).
4. **Clean Shutdown:** On Electron `before-quit`, gracefully terminate the spawned Express child process.

### Step 4: Dual-Engine Router (`cli-route` Integration)
In `submodules/cloud-studio/studio/server.mjs` (or an injected wrapper):
1. **Time Graph Rule:** The pregraph / time-graph step (`startPregraph`) MUST remain hardwired to the Cloud API (`storyatom-cloud-mcp` / OpenAI API). Never route the initial time graph generation through local CLIs.
2. **Chat & Media Tool Router:**
   - Detect available local CLIs via `D:\Luna Portal\Business\Projects\MorpheusWire\repos\cli-route`.
   - Provide engine routing: when user selects `Engine: Local CLI` or `Higgsfield CLI`, dispatch chat turns and media requests through `cli-route` session managers; otherwise fall back to cloud API default.

### Step 5: Verification & Testing Gates
1. **Build Gate:** `npm run build` succeeds across Electron and embedded Cloud Studio.
2. **Launch Gate:** Running `npm start` opens the Electron app displaying the Morpheus Wire Studio.
3. **Time Graph Gate:** Dragging `handoff/sample/orchids-gambit-treatment.pdf` triggers the API-backed story graph build and renders the graph in the right pane.
4. **No Regressions:** All unit tests in `submodules/cloud-studio/studio/*.test.mjs` continue to pass (`node --test "studio/*.test.mjs"`).

---

## 3. REPORTING & COMPLETION
When verified, commit all changes in `morpheuswire-local-electron`, push your branch to `origin feat/TASK-217-embed-cloud-studio-submodule`, open a PR, and report the commit SHA and launch test output.
