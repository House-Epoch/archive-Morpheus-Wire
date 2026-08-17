# Video Directing Pipeline v2 — implementation status

This branch now contains the executable layered Video v2 architecture described in PR #58.

## Implemented

- `clip_planner_agent` at Wave 9.
- `video_acting_agent` at Wave 10.
- `video_motion_agent` at Wave 11.
- Dedicated Morpheus rendered-frame context path, separate from intake/source images.
- Canonical opener patch ownership for `video_clip_plan_v2`, `video_acting_plan_v2`, `video_motion_plan_v2`.
- Deterministic `storyatom.video_generation.v2` compiler.
- Exact-once dialogue ownership validation, canonical speaker/text resolution, primary/extension separation, timestamp budget checks.
- Motion dialogue firewall: exact canonical spoken text cannot independently appear in Motion authority.
- Clip-level entity/state/mode/presence aggregation from owned frame bindings.
- Explicit chronological reference roles and self-contained v2 packages.
- Mixed handoff support: v2 replaces legacy clip packages only for containers that opt into the v2 plan.
- Regression tests for layered wave ownership, self-contained package output, duplicate dialogue rejection, and Motion dialogue leakage rejection.

## Validation note

The branch has no GitHub Actions run attached at the time this status was written, so the new tests have not been executed by CI from this PR. The repository also contains a pre-existing `canon.py` vs machine-roster mismatch for the already-existing Wave 2.2 / Wave 3.4 ownership metadata; this Video PR does not silently redefine those unrelated semantic namespaces.
