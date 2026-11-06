# Hybrid build wiring

## Flow

The hybrid is the default graph build. `story_atom_pregraph_start {project_id}` runs the whole chain in one background run (`kind: pregraph_build`): it reads the project's stored source and time points (the production slicer, ids unchanged), runs the waves, compiles, and writes the result into the store. The frozen engine is in `hybrid/`; the adapter is in `service/sa/hybrid/`.

| Step (`steps` in `story_atom_run`) | Wave | What it does |
|---|---|---|
| `roster` | W0 | Cast and place roster, lane pool |
| `time_graph` | W1 | Time Graph, 4 time points per call |
| `grouped` | W1 | Grouped calls (a, b, c) for the story-wide kinds |
| `culture_bind` | W2 | Culture, and the mop-up bind |
| `enrich` | W3 | Per entity, prop and building |
| `l5` | W4 | L5 story, frame and interior |
| `l6` | W4b | L6 pre-storyboard |
| `staging` | W5 | Staging, 4 time points per call, and halo |
| `compile` | - | Code compile into nodes |
| `write` | - | Write into the project graph |

- Poll `story_atom_run {run}` every few seconds until `done: true`. `steps` shows the wave; `graph_status` is confirmed from Story Atom's readback after the write.
- Every model call goes through the provider task ledger. An answered call is read from its receipt and never paid twice, including after a crash and resume.
- A failed call (after the governor's retries and the 180 s request timeout) leaves the run with failed calls. The next `story_atom_pregraph_start` (or `story_atom_pregraph_retry`) retries only those calls.
- `story_atom_enrich_start {project_id, force?}` reruns only the enrichment waves (W3 to compile) and rewrites the hybrid's own rows. One live run per project; `force: true` starts a new one after a finished run.
- A strict JSON schema fixes the shape of each answer only. Nothing in code checks, gates or repairs model output.

## Rollback

The legacy engine (`pregraph/`, Time Graph plus Graph Binding, steps `time_graph`, `inverted_collision_binding`, `parallel_2_wave_micro`) stays for one release.

- Set `STORY_ATOM_BUILD=legacy` in the service environment, or `config.build = 'legacy'`. `config.build` wins over the environment; the default is `hybrid`.
- The mode is read from the run config (`deps.pregraphConfig.build`) and then the service environment. With `legacy`, `story_atom_pregraph_start` and `story_atom_enrich_start` use the legacy engine. The stage-only tools `story_atom_timegraph_start` and `story_atom_graphbinding_start` work only in legacy mode; in hybrid mode they are refused with `HYBRID_BUILD_IS_ONE_RUN_USE_PREGRAPH_START`.
- `story_atom_addsource_build`: in hybrid mode it adds the source, then rebuilds the whole story through the hybrid (the hybrid reads the story as one piece). In legacy mode it builds only the new time points with the legacy engine.
- Unset the variable (or set `hybrid`) to return to the default. No data migration is needed: each build writes the same node kinds to the same store tables.
- After the release the legacy engine and this setting are removed.

## Operator notes

- Start the build once per project after ingest is done. Do not start a second one while a run is live: the call returns the same run (`already_running`).
- A build ends with failed calls only when the model provider failed them. Call `story_atom_pregraph_start` again; it pays only for the failed calls.
- `RUN_INTERRUPTED` (service restart): wait about 30 seconds and start again. Answered calls are replayed from their receipts.
- Confirm the mode of a run from `steps` in `story_atom_run`: hybrid steps start with `roster`, legacy steps start with `time_graph` and include `inverted_collision_binding`.
- The model is `config.hybridModel` (default `gpt-6-luna`); concurrency is `config.hybridConcurrency` (default 48). Cost and wall time per wave are in the run's metrics.
- Hosts read the same text from `skill/SKILL.md`, the tool descriptions and `service/sdk/host-instructions.mjs`; the per-skill notes are in `skills/sa-*/SKILL.md`.

## Field mapping

Source: `service/sa/hybrid/writer.mjs` (`writeHybridGraph(store, project_id, graph, { input, run })`), test `test/sa/hybrid-writer.test.mjs`.

General rules
- Time point number `n` -> production id `input.points[n-1].tp_id`. Ranges such as `0001-0004,0010` are expanded to ids (indexing only).
- Handles (`P01`, `L03`, slugs, names, aka) are resolved to node ids through the front graph members and names. A reference that does not resolve stays as the model wrote it (`speaker_name`, `owner_name`, `worn_by_name`); nothing is repaired or dropped.
- Nodes are written through `createNode` / `updateNodeMerged` (`service/sa/nodes.mjs`): one `sa_node_versions` snapshot per version and `born_from` rows in `sa_edges`, parents first (level order).
- `born_from` = DAG-allowed (`config/level_dag.json`) AND a reference the model stated (field refs, `involves`, `members`, `who`, `a`, `b`, speaker, wearer, plus people and place on screen for an action). Never between two nodes of the same kind (character to character is an alias merge in Story Atom).
- Provenance: `fields.provenance` (`evidence` | `inferred`) and `fields.evidence` (quote). Where the model gave per-value `{v, basis, quote}`, `fields.field_provenance[field] = {basis, quote}` as well, and `provenance` is `evidence` only when every given value is evidence. Item kinds with a `quote` are `evidence`, without are `inferred`. Dialogue lines are `evidence` (the line is its own quote). Action, camera, narrative voice, staging, prop states are the model's reading: `inferred`.
- Ids: `<kind prefix>_<name slug>` (`character_julie`), time point kinds `camera_time_point_0001`, `action_time_point_0001`, `narrative_voice_time_point_0001`, `dialogue_time_point_0001_1`, prop states `state_<prop>_<n>`, staging `information_scene_staging_<first time point of the board>`.
- Idempotent: every row written carries `fields._hybrid = {key, run}`. A rewrite updates those rows in place (new version only when something changed; media links stay), removes those the graph no longer has (retires them instead when they hold media) and never touches rows without `_hybrid`.

| Hybrid | Store | Fields |
|---|---|---|
| `people[]` + node `characters` | `characters` | `age build face skin eyes voice gender height` from identity `.v`; `hair_color` = hair; `marks[]`; `appearance` = gender, height; `identity` (raw `{v,basis,quote}`); `field_provenance`; `people` = group count; `person_kind`, `aka`, `species: animal`; `wardrobe` (one line) and `wardrobe_states` (ids); `time_points` = roster/index tps plus tps on screen; semantic `positioned_at` (place, tps) |
| `places[]` + node `locations` | `locations` | `parent` (building node id), `building`, `room`, `walls`, `views`, `exterior`, `facing`, `doors` (+ `a_node`, `b_node`), `appearance` = the six wall lines in bearing order, `interior_exterior` (majority of the Time Graph INT/EXT), `room_matters` (a room that has its own scenes) |
| node `props` | `props` | `appearance` = look `.v`, `look` (raw), `owner` (character id, else `owner_name`), `names`, `states`, `field_provenance`; semantic `held_by` (holder, tps from the Time Graph) |
| prop `states[]` | `state` (one per state, born_from the prop) | `of_node`, `differences` (look, else state), `condition: other`, `cause`; suggested, never confirmed |
| node `wardrobe` (state) | `wardrobe` | `worn_by[]` (character id), `appearance` = headwear; top; bottoms; footwear, `pieces` (raw V), `field_provenance`, `state`, `occasion`, `cause`, `condition`, `carried`, `starts_tp`, `holds`, `spans`; `time_points` = spans (the tiled states); born_from the wearer |
| node `camera.<tp>` | `camera` | `shot angle move subject`, `time_graph` (raw), `staging` (below) |
| staging frame | `camera.fields.staging` and `information` node `information_scene_staging_<first tp>` (one per board of 4) `fields.staging[tp id]` | `shot`, `angle`, `wall_faced` (bearing), `wall_view` (the declared line of that wall), `why`, `place` (node id), `visible_cast[]` = `{id, screen_position ("left, foreground"), screen, depth, facing, posture, wearing (wardrobe node id), lip_sync (speaks in that moment)}`, `referenced_cast` (on the Time Graph moment but not in frame), `props`, `background`, `ambient_sound`, `look` |
| Time Graph action + `doing` | `action` (`action_time_point_NNNN`) | `name`/`description` = action text, `fields.doing[{who,name,doing}]`; semantic `done_by` (person with a `doing`), `involves` (other people, place, props); born_from people on screen and the place |
| Time Graph dialogue | `dialogue` (one per line) | `name`/`fields.line` = the exact line, `speaker` (character id, else `speaker_name`), `start_time_point`, `delivery` (`off_screen` when the speaker is not on screen, else `on_camera`); semantic `spoken_by` (+ `position: off_screen`); born_from the speaker |
| node `narrative_voice.<tp>` | `narrative_voice` | `text` |
| `time_of_day.<value>`, `story_time` lanes | `time_of_day`, `story_time` | `value`; `h name period order kind` |
| items: `genre theme setting era principles tone world existence advancements culture events factions narratives information goals conflicts arcs plot relationships motifs color sound ambience progression`, `space`, `time`, `media_style` | same kind | name from the kind's main field (`goals`: who + want; `plot`: beat; `relationships`: a / b ...), description from the first prose field, all model fields kept, plus `<field>_node` for resolved refs (`who_node`, `members_node`, ...) |
| `character_interior`, `narrator`, `perspective` whose person resolves to a `characters` node by the roster id the item carries (`who_id` / `whose_id`, matched exactly; answers written before those fields existed resolve `who` / `whose` as a handle or exact name) | no node: folded into that character's `fields` | `interior[]` = `{backstory, hides, believes, fears, time_points, provenance, evidence}`; `narrator[]` = `{mode, time_points, provenance, evidence}`; `perspective[]` = `{how, time_points, provenance, evidence}` (always arrays, one entry per model item, `time_points` = production ids of the item's spans; handles swapped for names; the character's own `time_points` and description are unchanged). A narrator or perspective that does not resolve to a character (`none`, a camera-only viewpoint) keeps its own node as above. A rewrite removes rows an earlier build wrote for items that now fold. Wardrobe stays separate nodes. |
| per time point (Time Graph) | `sa_time_points` row | `location` (place node id), `cast[]`, `props[]`, `action`, `dialogue[{line, speaker (name), delivery}]`, `time_of_day` (the tiled value from `time_of_day_by_tp`, the time-of-day change points of TASK time_of_day; only when it is one of the production values: dawn, morning, midday, afternoon, late_afternoon, dusk, evening, night; otherwise the value lives on the `time_of_day` node) |

Not written: `scene_flow` / `beat` on time points (the story map derives them), cast sheets and any media (media waves own those).
