# Morpheus local rebuild Phase 6: UI

Date: 2026-10-22. Domain: Business. Single implementation writer; independent read-only GPT-6.1 Sol review.
Baseline: `510bd8c3fe40f588c6230f8e32fad9e64c6c674c`, branch `codex/morpheus-local-rebuild-r0-20261021`.
Status: **independent PASS for Phase 6 local browser and MCP scope**. All required gates passed; commit/push receipt follows in the operational report.

## Delivered behavior

The retained shell now routes the project through `NativeShowcase`: exactly Graph Navigator and Video. The original legacy showcase remains an unused source component, not a reachable third project view. Settings, project shelf and return navigation remain operational; the guided tour targets the new screens.

Graph Navigator reads native Story Atom tables rather than the old renderer projection. It provides a graph plane, vertical zoom, horizontal story scope, search, and a node track which becomes the detail panel. Details show source slices, incident connections and linked current/historical media. Character detail includes profile media, state media and associated timepoint frames. Circular nodes contain media; timepoint frames fit the source aspect ratio with rounded corners. Existing positions are retained when adding nodes; new nodes originate at a connected parent, find non-overlapping space and animate outward. Responsive sizing and reduced-motion behavior are supported. Local revision polling refreshes the canonical graph without inventing a streaming service.

Video has editable multiple video/audio tracks, media insertion, track assignment, start/trim/duration in frames, volume/mute, split, remove, undo/redo, explicit save, Remotion Player preview and local MP4 rendering. Tasks from the persistent project chat appear inside Video. Timeline JSON lives at `video-editor/timeline.json` in the selected project. File locks and revision comparison protect conflicting saves; renders have a project lock and unique output paths. Media paths remain confined to verified project files. Remotion packages are pinned together at 4.0.538. Rendering uses an installed Chromium browser and refuses runtime browser downloads.

The same host powers `timeline_read`, `timeline_save`, `timeline_render` in the shared local dispatcher and project-chat MCP, and `node apps/morpheus-studio/electron/video-editor.cjs read|save|render PROJECT [TIMELINE_JSON]` for terminal agents. The frozen 70-tool inventory is preserved, with exactly these three local extensions. In-app chat guidance includes the new tools. No model execution or paid media generation was needed for this proof.

## Four host/UI parity closures

- `open_workspace`: native nodes/timepoints/edges/sources/workspaces/media/history plus revision-poll envelope; live Graph Navigator uses it.
- `service_status`: observed local store, build fingerprint, capabilities and executable presence; no inferred cloud/packaging readiness.
- `verify_workspace`: native table read, real confined media-file checks and media-target checks; failed/missing prerequisites return unverified.
- `get_connection_status`: actual Higgsfield CLI identity query and local storage/SDK observations. CLI model execution remains explicitly `not_checked`, since installation cannot prove provider authentication or execution.

These are local host adaptations, not identical cloud widget/auth transport. Live receipt: `D:/Luna Portal/Tools/state/NK-Onyx/phase6/host-receipts.json`.

## Real proof

Original Harbor Light and Phase 5 evidence are preserved. Proof copy: `D:/Luna Portal/Tools/state/NK-Onyx/phase6/harbor-light`. Its native graph revision 25 contains 14 story nodes, one timepoint and five actual existing Harbor Light assets linked through the normal reserve/finalize/link operations. Audio was extracted from the real original video. Import paths and hashes are in `phase6/media-import.json`; no generated placeholder media was used.

Playwright drove the actual localhost:5186 host with no IPC/network mocks: graph, zoom/scope, Mara detail with state media, source slices, Video track edits, Save, Undo, Redo, Save, actual Remotion render, reload and persistent readback. It separately exercised all six Settings sections, back to the project, shelf/reopen, the task track, and 1600x1050 / 1100x850 viewports. Both final receipts report zero page errors.

UI render: `D:/Luna Portal/Tools/state/NK-Onyx/phase6/harbor-light/video-editor/renders/cut-r3-e296e81e-53c5-425d-a2c3-0b87e824ddb4.mp4`.
MCP render: `D:/Luna Portal/Tools/state/NK-Onyx/phase6/harbor-light/video-editor/renders/cut-r3-02debefd-e7a4-4f34-a9fb-1e50446281e7.mp4`.
Both are real 1280x720 H.264/AAC, 30 fps, 90 video frames, 3.008 seconds. Independent review measured non-silent MCP audio (mean -37.5 dB, peak -20.4 dB). MCP rendering was invoked through the real dispatcher without a browser-path override.

Screenshot directory: `D:/Luna Portal/Tools/state/NK-Onyx/phase6/`.

| Screenshot | Evidence |
| --- | --- |
| `graph-final.png` | Final graph plane and node track |
| `cast-final.png` | Cast profile, state variants, source and connected media |
| `timepoint.png` | Timepoint source slice/media |
| `video-edit.png` | Editable tracks and saved revision 3 |
| `render-complete.png` | Actual returned MP4 and playback element |
| `tracks-and-tasks.png` | Video 1/2, Audio 1/2 and completed actual proof task |
| `settings.png` | Settings navigation |
| `shelf.png` | Project shelf return |
| `graph-compact.png` | Responsive 1100x850 graph |

## Gates and independent validation

- Full pytest: **800 passed, 5 skipped**, 163.72 seconds, exit 0.
- npm component suite: **68 passed**, exit 0.
- Both TypeScript checks: exit 0. Vite production build: exit 0.
- Focused native/host suites: 85 passed. Node timeline host: 1 passed.
- Source fingerprints: all 101 inspected files unchanged across settled gates and independently matched afterward.
- Independent GPT-6.1 Sol: **PASS ? Phase 6 local browser and MCP scope**. Real browser, host reads, actual render codecs/duration/audio and final gate receipts independently checked. See `evidence/phase6/validation.json`.

Exact commands and receipts are in `evidence/phase6/gates.json`. Source hashes record original working bytes; `source-git-blobs.json` separately records normalized staged Git bytes. Offline component fixtures are explicitly labeled in tests; the retained browser and render proof uses actual native files and host calls.

## Retained failures and limits

Two intermediate source/dispatch regressions were detected by real browser/host readback; earlier files returned to their baseline content. The exact cause was not established. The native showcase was isolated from the legacy showcase, the dispatcher was restored, and final source fingerprints are checked across gates. Retained intermediate logs are `pytest-dispatch-regression.log` and `pytest-inventory-regression.log`; failures are not counted as passing evidence. Old exact-70 assertions were strengthened to preserve every frozen tool and require exactly the three new extensions.

Undo originally restored an old disk revision after Save; an independent finding led to a separate authoritative disk revision and a component regression test. Copying the Phase 5 chat initially preserved its old directory binding; its copied history was archived outside the proof project, and the existing chat task API initialized a new bound session with a completed task referencing the actual first render. No fake completed agent run or approval is claimed.

This phase proves the local browser host and agent dispatcher. Phase 7 three-access-point project acceptance and Phase 8 packaged Electron/fresh-machine proof remain outside this result. Render composition sources are included in the packaging file list, but no installer is certified here. Legacy projects without native Story Atom state receive an explicit native-graph-required error; no lossy legacy graph migration is invented. Browser/app profiles, original media, node_modules and graphify output are excluded from this commit. Existing untracked prior-phase evidence is preserved.

## Orchestrator Notes

Single writer root; separate read-only validator `/root/phase6_validate`. Final gates and unchanged source fingerprints are independently accepted. Remaining delivery step: explicit staged-path review, required-trailer commit and verified push. Operational report: `D:/Luna Portal/Tools/state/NK-Onyx/morpheus-phase6-report.md`.
