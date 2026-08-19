# Frozen Orchid short-film smoke source

This fixture is the immutable output of the one-time Story Atom project
`orchid-handoff-smoke-final-20260818` (balanced, short-film, frame-budget guide
24). Smoke tests consume these JSON files directly. They must never rerun Story
Atom or call a media provider.

- `project_graph.json`: exact scoped graph export, SHA-256
  `57bafdff70c329960d597b1c0c894bb9e39cb8a45b473e77b0f350d600f07e76`
- `generation_packages.json`: exact scoped package export, SHA-256
  `c73184f635b7f536b04544affc805b21ffe03753737e98819fa5239832e7f585`
- authoring revision:
  `sha256:31653bbfd95f91db405e9f9f63379d395f865e2588898f66bc7b3d424b0d19d8`

The Story Atom export contains 328 packages, including 134 authored frames and
30 clip packages. Any
authored package gaps are preserved verbatim as test input; the transport smoke
must expose them and must not repair, reinterpret, or drop their data.

`smoke_production_state.json` overlays one user-supplied text artifact for one
cast, prop, and location. The files are deliberately text, not images: the
smoke proves branch resolution and package movement without media execution.
