# Orchid reference-contract smoke fixture

This is the media-free Story Atom graph/package capture from the 2026-08-18
balanced, 24-frame Orchid development run. The graph and packages are preserved
as authored. The package smoke reader does not repair their identifiers or
semantic fields.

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
  --verify-repeat
```
