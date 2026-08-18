# Orchid wave-4 package smoke fixture

Captured from the local `The Orchid and the Florist - Reference Contract Dev`
run on 2026-08-18, after Story Atom completed wave 4 and before any media was
generated.

The fixture intentionally preserves the observed authoring defect: the cast
agent returned malformed JSON, so the graph has ten `state_` rows but no
`cast_` rows. Story Atom's package handoff records ten `state_cast_missing`
gaps and emits prop/location packages only. That makes the fixture useful for
detecting silent drops instead of merely proving a healthy happy path.

Included:

- `story_atom/sw_orchid_wave4_20260818/graph/project_graph.json`: exact
  481-node authored graph.
- `story_atom/sw_orchid_wave4_20260818/graph/generation_packages.feature-length.json`:
  exact 149-package handoff.

No images, video, provider responses, credentials, source manuscript, Store
database, or agent prompt traces are included.

Run the text-only smoke trace with:

```powershell
python -m pipeline.storyatom.package_smoke `
  tests/fixtures/storyatom_package_smoke/orchid_wave4_20260818 `
  .tmp/package-smoke `
  --scope feature-length `
  --verify-repeat `
  --expect-trace-hash 15b8ad6c7778803b836e3c704314b29d0945720d913850ef001582c738af65c6
```

The command exits non-zero if the same fixture produces a different trace or
if its pinned fingerprint changes. Inspect `summary.txt` for counts,
`report.json` for coverage/drops, and the JSONL files for every exact package
and authored gap.
