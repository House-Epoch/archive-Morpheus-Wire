# Story Atom Runner

How Morpheus Wire runs the vendored Story Atom authoring engine. The full
per-pin changelog lived here until 2026-09-29; it is recoverable from git
history (`git show 20591f88^:"docs/01-architecture/Story Atom Runner.md"`).
This file keeps only the standing contract.

## Boundary

- Runtime code never imports from `vendors/` (enforced by
  `core/vendor_pins.py`). Story Atom executes as a child process:
  `sys.executable -m pipeline.storyatom.local_cli`, which invokes the
  vendored engine, with `cwd` inside the submodule and an
  absolute `STORYATOM_SANDBOX_ROOT` pointing at `<project_dir>/story_atom`, so
  project sandboxes never pollute the vendored checkout.
- Local Electron outline runs read one global provider/model configuration from
  the local workspace SQLite catalog. Its CAS revision is snapshotted into the
  run row before Story Atom starts; changing Settings affects future runs only.
  The per-project row used during the prototype was migrated into this global
  record and removed, so projects do not own model choices.
- For the verified Codex CLI route, Morpheus starts a loopback-only adapter and
  routes every Story Atom tier to the frozen model. External API keys are
  removed from that child environment, CLI retries are disabled, and Story
  Atom remains responsible for prompt construction, parsing, validation,
  receipts, Store writes and packages. The adapter records requested/actual
  model evidence, CLI version, usage and the CLI permission flags; subscription
  cost stays unknown when the CLI does not report a charge. The global setting
  records `danger-full-access` with approval policy `never`; the Codex process
  starts in the selected local project directory. These flags affect that CLI
  process only and do not change machine-wide Codex settings.
- Story Atom is the `story_atom` skill: its engine is plain files in `skills/story_atom/engine`,
  tracked and edited in this repository; there is no submodule and nothing is pushed to the
  Story Atom repo. `skills/story_atom/STORY_ATOM_REF` records the upstream commit it started from.


## One skill, one launch

Story Atom runs whole. The director converses with the creator, records the project settings
(`update_brief`), keeps notes in `source_files/pitch.md`, and launches with `launch_story_atom`.
At launch the studio gathers the source (`pipeline/storyatom/sources.py`): the whole conversation
(`source_files/conversation.md`), every document and image the creator dropped in
(`references/dropbox/`) and the notes, each a canonical source in `source_files/source_index.json`.
It writes the launch form (`source_files/onboarding_config.json`: scope, style, aspect, creative
freedom, expand-prompt, dialogue policy) and runs the `story` stage: Story Atom's authoring pass
through `pipeline.storyatom.local_cli` on the selected CLI model, then the scene and shot handoff.
There are no per-wave skills and no Morpheus copies of Story Atom's agent prompts; the engine reads
its own `agent_prompts/`. Everything after it (moodboard, reference plates built from the graph, the
cut, Director Boards, video) reads the graph Story Atom returns.

## Semantic authority

- `store.db` in the sandbox is the authoring authority; `project_graph.json`
  is Story Atom's projection of it. Morpheus edits land as patch sets under
  `asks/` and are applied before a wave runs (ADR-010). ADR-001: Story Atom is
  the only story model — no Morpheus-side graph, no translation layer.

## Subcommands Morpheus uses

- `intake` — vendor source material into the sandbox.
- `run --waves … --gate none` — execute authoring waves.
- `package` — emit the compiled graph packages the pipeline consumes.
- Stage bundles on the wire map onto wave lists; the video bundle is
  clip planning → acting/dialogue ownership → motion.

## Exit code contract (Reliability Contract rule 4)

- `0` success · `2` authoring problem (`needs_input`; problem lines are the
  message) · `75` revision changed (replan once) · `124` watchdog
  (`retry_transient`). A vendor exit code is never filed as unknown.

## Pin discipline

- `skills/story_atom/STORY_ATOM_REF` records the upstream Story Atom commit the engine
  started from, and `skills/story_atom/engine/.story_atom_ref` stamps the same commit so
  `core/vendor_pins.py` reports the engine as aligned. Morpheus changes to the engine are
  ordinary commits here. To take newer upstream work, copy it in, update both files to
  the new upstream commit, and run the storyatom adapter and readiness tests.
- The current local Codex transport extension changes only
  `storyatom/config.py` and `storyatom/llm/client.py` in the checked-out vendor.
  It is an uncommitted working-tree patch against the existing pin, adapted
  from the explicitly authorized `House-Epoch/VYIO` process lifecycle pattern
  at `bc2d28743645296526e08d7359d845e1506c2c46`; VYIO itself was not modified.
  Promote this patch through the normal Story Atom pin workflow before treating
  it as a clean pinned release.
- The current local Codex transport extension changes only
  `storyatom/config.py` and `storyatom/llm/client.py` in the checked-out vendor.
  It is an uncommitted working-tree patch against the existing pin, adapted
  from the explicitly authorized `House-Epoch/VYIO` process lifecycle pattern
  at `bc2d28743645296526e08d7359d845e1506c2c46`; VYIO itself was not modified.
  This patch must be promoted through the normal Story Atom pin workflow before
  it can be treated as a clean pinned release.
