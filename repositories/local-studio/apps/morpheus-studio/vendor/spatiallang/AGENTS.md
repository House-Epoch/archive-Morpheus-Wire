---
type: guide
status: active
tags: [spatiallang, agents, mcp, start]
relatedTo: [docs/AGENT_WORLDS.md, docs/AGENT_SCENES.md, src/core/guide.ts, src/mcp.ts]
---

# SpatialLang: start here (agents)

SpatialLang turns a story into a 3D world and camera-checked video. You describe places and scenes as
JSX; the engine builds the 3D, places the cameras and checks every shot. This text is also what the
SpatialLang MCP server sends every agent that connects, so it is the one place to start.

## The pipeline

1. **Story slice to world:** read `spatial_guide topic=worlds` (file `docs/AGENT_WORLDS.md`).
   One world per story; each slice adds the places it needs and reuses the rest.
2. **Scenes, shots and video:** read `spatial_guide topic=scenes` (file `docs/AGENT_SCENES.md`).
   `scope` (look) → `scene apply` → `preview` (fix until `[SPX OK]`) → `video` → `storyboard`.
3. **Reference when you need it:** `spatial_guide topic=jsx | stickers | materials | loop | tools`.

Read a step's guide before your first write in that step. MCP tools and the CLI do the same things:
`spatial_scene` = `npx tsx src/cli.ts -w <world> scene`. In Git Bash set `MSYS_NO_PATHCONV=1`.

## Rules

- Renders, previews and videos need the studio running: `npm run dev` in the repo (port 3000), or the production server (`npm run start`).
- Characters default to the rigged Meshy GLB Mannequin (`body="mannequin"`, with `"pill"` stand-in mode available in the Studio header). Every 2K (`2560x1440`) image and video carries an `A001`–`Z999` surface callout pill on each item in view, plus `legend.txt`, `tags.json`, and an optional `_clean` pass. No legend is drawn on any picture: `legend.txt` collapses repeated descriptors (`A005–A012`), and each panel's prompt says what its tags are.
- In scenes, name the shot type and who it is on (`<Shot type="ots" over="min_ju" on="mei" />`), or bind a camera rig (`rig="cam_1"`) with `tripod`, `dolly`, `fly`, `tracking`, `follow`, or `orbital` behaviors.
- For stateless remote MCP / Railway clients where storage lives on the calling app or device: use `spatial_bundle_load`, `spatial_bundle_export`, and `spatial_job` (or pass `jobId` / `bundle` directly to any tool call) to upload a `WorldBundle`, apply edits in an isolated workspace, and take the updated `WorldBundle` back. Rendered files stay in the job until you fetch them: `GET /api/jobs/<jobId>/files` lists them (`?prefix=video_<scene>/` narrows it), `GET /api/jobs/<jobId>/files/<path>` sends the bytes. Jobs expire after an hour without use, so fetch before then.
- A preview or video is done only when it ends in `[SPX OK]`.
- When the output is wrong but the JSX is right, it is an engine bug. Report it with the scene id
  and time; if you are working on the engine, fix it there and add a check, never hand-tune one scene.
- Do not stage sexual or intimate content involving anyone under 18.
- Never commit secrets. The Meshy key is read from the environment (`MESHY_API`) only when
  generating clips.
- Agents started in this repo get the MCP server automatically: `.mcp.json` (Claude Code) and
  `.codex/config.toml` (Codex). Without MCP, the CLI does the same: `npx tsx src/cli.ts guide <topic>`.
- Full reference for people: `docs/USAGE.md`.
