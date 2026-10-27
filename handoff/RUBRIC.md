# Morpheus Wire Studio — L1–L6 Socratic Grading Rubric & Testing Tree (Agent Evaluation Standard)

See canonical documentation in [[Business/Projects/MorpheusWire/Plans/RUBRIC-Socratic-Chat-Evaluation.md]].

## Quick Reference
- **L1–L6 Schema:** Defined in `storyatom-cloud-mcp/config/level_dag.json` (L1: Foundations/Time, L2: Context/Era, L3: World, L4: Cast/Places, L5: Drama/Goals, L6: Style/Wardrobe/Camera).
- **Direct vs Inbox Writes:**
  - Direct atomic field updates: `fill_fields(action: 'write')`
  - Complex / structural ripples: `graph_note(action: 'note' | 'correction')` -> `inbox_N`
- **6-Axis 100-Point Rubric:** Passing threshold $\ge 88/100$ with zero fatal leaks or unhandled errors.
- **Testing Tree:** 4 phases, 19 validation gates (`T1.1` to `T4.5`).
