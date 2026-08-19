# Orchid reference-contract smoke fixture

This is the persistent media-free Story Atom graph/package capture from the
last 2026-08-18 Orchid development run. The run was requested as a balanced,
24-frame short film, but this captured handoff is feature-length and stops
before frame/clip authorship. The mismatch is intentionally retained so the
smoke operation proves it can expose an incomplete handoff instead of merely
replaying one successfully.
The graph and packages are preserved exactly as authored. The package smoke
reader does not repair their identifiers or semantic fields.

The fixture intentionally retains the complete graph store projection, including
historical state CIDs from earlier calls and the final exact-binding state CIDs.
That makes rerun retention and transport drops observable rather than hiding
them in a hand-edited fixture.

`smoke_production_state.json` overlays three deterministic operator bindings:
one cast, one prop and one location. Their `.txt` assets are existence markers,
not images. They exercise supplied-reference resolution while every other base
package exercises generated-reference resolution, with zero provider calls.

Run from the Morpheus repository root:

```powershell
python -m pipeline.storyatom.package_smoke `
  tests/fixtures/storyatom_package_smoke/orchid_reference_contract_20260818 `
  .artifacts/package-smoke `
  --scope feature-length `
  --state tests/fixtures/storyatom_package_smoke/orchid_reference_contract_20260818/smoke_production_state.json `
  --expectations tests/fixtures/storyatom_package_smoke/orchid_reference_contract_20260818/desired_short_film_handoff.json `
  --verify-repeat
```

That command currently returns non-zero by design and records the exact scope,
frame, clip, gap and drop mismatches. Replace this fixture only with another
verbatim Story Atom capture; never hand-edit graph truth to make the audit pass.
