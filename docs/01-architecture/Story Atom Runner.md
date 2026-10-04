# Story Atom Runner

How Morpheus Wire runs the vendored Story Atom authoring engine. The full
per-pin changelog lived here until 2026-09-29; it is recoverable from git
history (`git show 20591f88^:"docs/01-architecture/Story Atom Runner.md"`).
This file keeps only the standing contract.

## Boundary

- Runtime code never imports from `vendors/` (enforced by
  `core/vendor_pins.py`). Story Atom executes as a child process:
  `sys.executable -m pipeline.storyatom.hosted_cli`, whose wrapper invokes the
  vendored engine, with `cwd` inside the submodule and an
  absolute `STORYATOM_SANDBOX_ROOT` pointing at `<project_dir>/story_atom`, so
  project sandboxes never pollute the vendored checkout.
- The submodule is `vendors/story_atom` (see `.gitmodules`). If
  `vendors/story_atom/storyatom/__init__.py` is missing, run
  `git submodule update --init`.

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

- `vendors/STORY_ATOM_REF` owns the authored pin; `core/vendor_pins.py` verifies
  it against the submodule. Bump it with
  `scripts/bump_story_atom.py`, run the storyatom adapter/readiness tests,
  and record what changed in the commit message.
