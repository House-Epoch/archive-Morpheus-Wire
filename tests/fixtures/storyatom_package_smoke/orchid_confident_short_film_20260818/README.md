# Frozen Orchid short-film smoke source

This fixture is the immutable output of the one-time Story Atom project
`orchid-handoff-smoke-final-20260818` (balanced, short-film, frame-budget guide
24). Smoke tests consume these JSON files directly. They must never rerun Story
Atom or call a media provider.

- `project_graph.json`: exact scoped graph export, SHA-256
  `57bafdff70c329960d597b1c0c894bb9e39cb8a45b473e77b0f350d600f07e76`
- `generation_packages.json`: exact scoped package export, SHA-256
  `e5306196d8e2e2073f93e43365d66d8b949327a9e5896e6d13481a711ab4c5d4`
- authoring revision:
  `sha256:a9e64d5dabc96732d6dedcc84d80888a0f20ab5428a670b563c5230cab0b669d`

The Story Atom export contains 134 authored frames and 30 clip packages. Any
authored package gaps are preserved verbatim as test input; the transport smoke
must expose them and must not repair, reinterpret, or drop their data.

`smoke_production_state.json` overlays one user-supplied text artifact for one
cast, prop, and location. The files are deliberately text, not images: the
smoke proves branch resolution and package movement without media execution.
