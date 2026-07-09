# Morpheus Wire — Web Runtime Skills

This file documents the supported top-level skill surface for Morpheus Wire agents.
Skills execute inside the project runtime and use project-relative artifact paths.
In web deployment, generated outputs are synced to Supabase-backed project storage
and served through the deployed gateway; do not treat the runtime filesystem as canonical.

The active pipeline uses a single native-audio video path: dialogue and ambience
are delivered inside the structured `AUDIO:` section of each Grok video prompt.

---

## `graph_sketch_correct`

Lucid-merge sketch corrector for agents: **full mechanical bootstrap**, import
Lucid export, build `DET_ACTIVE_SCHEMA`, **graph-edit** the proposed file
(coding-agent style CorrectionBatch + field usage), apply allowlisted ops,
optionally freeze Stage 1 topology.

```
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --bootstrap
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --bootstrap --graph-edit --edit-role story
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --graph-edit --edit-role bible
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --freeze-topology
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --packet-only
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --import-lucid EXPORT.json
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --ops-file ops.json
python pipeline/agent/skills/graph_sketch_correct --project-dir PATH --llm --write-ops ops_out.json
```

Wrapper: `python scripts/sketch_correct_graph.py …`

| Arg | Description |
|---|---|
| `--bootstrap` | Full Lucid-style mechanical bootstrap → proposed `narrative_graph.json` |
| `--graph-edit` | Graph-edit agent: load graph file, emit CorrectionBatch, apply+save |
| `--edit-role` | `bible` \| `story` \| `unified` (with `--graph-edit`) |
| `--freeze-topology` | Stage 1 approve: set `claim_meta.topology_frozen` |
| `--import-lucid` | Lucid export JSON file or directory (`sketch_raw.json` bundle) |
| `--apply-sketch` | After import, run sketch layer on existing graph |
| `--packet-only` | Write `creative_output/det_active_schema.json` and exit |
| `--ops-file` | CorrectionBatch JSON or list of ops |
| `--llm` | Call grok-latest structured corrector |
| `--dry-run` | Apply ops without saving |

Field usage catalog (agent contract): `pipeline/graph/field_usage.py`  
System prompt: `agent_prompts/stage1/graph_edit_agent.md`

**LLM routing:** graph-edit / corrector / claim invent always use **xAI Grok**
(`MORPHEUSWIRE_GRAPH_EDIT_MODEL` or `MORPHEUSWIRE_GROK_MODEL` / `grok-latest`),
even when `MORPHEUSWIRE_LLM_PROVIDER=deepseek`. Field enrichment uses **DeepSeek**
(`MORPHEUSWIRE_ENRICH_PROVIDER`, key `DEEPSEEK_API`). See `pipeline/llm/task_routing.py`.

---

## `sw_read_manifest`

Reads `/api/project/current` from the active runtime and prints a condensed project summary.

```
./sw_read_manifest
```

---

## `sw_queue_update`

Queues a manifest micro-update JSON for the active project runtime. The queue file
is a project-relative artifact mirror that the deployed pipeline consumes and
syncs through the normal storage path.

```
./sw_queue_update --payload '{"key": "value"}'
```

| Arg | Required | Description |
|---|---|---|
| `--payload` | yes | JSON string; markdown fences are stripped automatically |

---

## `sw_update_state`

Reads `logs/{agent}/state.json`, merges new fields, and writes it back as a
project-relative runtime artifact.

```
./sw_update_state --agent director --status done --sub-phase review
```

| Arg | Required | Description |
|---|---|---|
| `--agent` | yes | Agent ID |
| `--status` | yes | New status value |
| `--sub-phase` | no | Optional sub-phase string |
| `--file` | no | Override output path |

---

## `sw_generate_image`

POSTs to `/internal/fresh-generation` using the Nano Banana generation chain.

```
./sw_generate_image --prompt "A greenhouse at golden hour" --out assets/frame_01.png
```

| Arg | Required | Default | Description |
|---|---|---|---|
| `--prompt` | yes | — | Generation prompt |
| `--out` | yes | — | Project-relative output artifact path |
| `--size` | no | `landscape_16_9` | Image size preset |
| `--reference-image` | no | — | Optional project artifact reference image path (repeatable) |
| `--image-search` | no | `false` | Enable image grounding |
| `--google-search` | no | `false` | Enable web grounding |

---

## `sw_edit_image`

POSTs to `/internal/edit-image` using the Nano Banana edit chain.

```
./sw_edit_image --input assets/frame_01.png --prompt "make the coat red" --out assets/frame_01_edit.png
```

| Arg | Required | Description |
|---|---|---|
| `--input` | yes | Source image artifact path |
| `--prompt` | yes | Edit instruction |
| `--out` | yes | Project-relative output artifact path |

---

## `sw_query_graph_database`

Friendly wrapper around `graph_query` for database-style graph lookups.

```
./sw_query_graph_database --type frame --filter '{"beat_id":"beat_04"}'
./sw_query_graph_database --frame-context f_014
```

---

## `sw_grep_research`

Searches project and support text files for matches.

```
./sw_grep_research --pattern "dialogue density" --path reports
```

| Arg | Required | Description |
|---|---|---|
| `--pattern` | yes | Regex pattern |
| `--path` | no | Relative search root inside the project artifact tree |
| `--max-results` | no | Max matches to print |

---

## `sw_generate_video`

POSTs to `/internal/generate-video` using the single active path: Grok
native-audio video. Spoken dialogue and ambience belong in the prompt's
structured `AUDIO:` section.

```
./sw_generate_video --image assets/frame_01.png --prompt "slow push with native dialogue" --out render/clip_01.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--image` | no | Input image artifact path |
| `--prompt` | yes | Structured motion + native-audio prompt |
| `--out` | yes | Project-relative output artifact path |
| `--duration` | no | Optional duration in seconds |

---

## `sw_extend_video`

POSTs to `/internal/extend-video` using Grok video extension on Replicate.

```
./sw_extend_video --video render/clip_01.mp4 --prompt "continue the slow dolly and keep the same mood" --out render/clip_01_ext.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--video` | yes | Source video artifact path |
| `--out` | yes | Project-relative output video artifact path |
| `--prompt` | no | Optional extension instruction |
| `--duration` | no | Extension duration in seconds |

---

## `sw_generate_transition`

POSTs to `/internal/generate-video-transition` using Seedance clip-to-clip
video references.

```
./sw_generate_transition --prev-video video/transitions/sources/f_001__f_002_tail.mp4 --next-video video/transitions/sources/f_001__f_002_head.mp4 --prompt "bridge the motion without new dialogue" --out video/transitions/f_001__f_002.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--prev-video` | yes | Previous clip tail reference |
| `--next-video` | yes | Next clip head reference |
| `--prompt` | yes | Transition prompt |
| `--out` | yes | Project-relative output video artifact path |
| `--duration` | no | Duration in seconds, or `-1` for model-chosen |
| `--resolution` | no | Seedance output resolution |

---

## `skill_extract_last_frame`

Extracts the last frame of a video using `ffmpeg`.

```
./skill_extract_last_frame --video render/clip_01.mp4 --out assets/last_frame.png
```

| Arg | Required | Description |
|---|---|---|
| `--video` | yes | Input video artifact path |
| `--out` | yes | Project-relative output image artifact path |

---

## `skill_verify_media`

Runs `ffprobe` on a media file and prints formatted metadata.

```
./skill_verify_media --file render/clip_01.mp4
```

| Arg | Required | Description |
|---|---|---|
| `--file` | yes | Project media artifact to inspect |

---

## `sw_migrate_prompt_size_keys`

Audits prompt JSON artifacts and normalizes legacy `image_size` keys to the
current `size` schema. Default mode is audit-only; add `--apply` to rewrite.

```
./sw_migrate_prompt_size_keys --roots projects --report logs/prompt_size_audit.json
./sw_migrate_prompt_size_keys --roots projects --apply
```

| Arg | Required | Description |
|---|---|---|
| `--roots` | no | One or more directories to scan recursively |
| `--apply` | no | Rewrite legacy prompt JSONs in place |
| `--report` | no | Optional JSON summary output path |

---

## Graph Utility Skills

The web runtime also depends on the graph-oriented utility scripts such as
`graph_materialize`, `graph_assemble_prompts`, `graph_generate_assets`,
`graph_sync_assets`, and related validation helpers.
These operate on the canonical graph and prompt pipeline, then hand artifacts
back to the same cloud-syncable project storage contract.
