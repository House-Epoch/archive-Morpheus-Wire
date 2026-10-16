---
name: morpheus-director-boards
description: Plan and execute six-cell Director Boards from the approved story cut, style guide and reference plates.
---

# Director Boards

Read `get_project_state`, the saved cut and its ordered block ids. Confirm the intended cut with the creator before saving it with `set_cut`. For each block, inspect its story moments, linked reference plates and continuity; then call `plan_board` with that block's id and the six shot directions. Preserve the returned layout, route, input list and checks. A plan is not a rendered board.

If provider dispatch is available, discover the exact provider tool/schema, freeze the returned request with `prepare_provider_job`, and obtain approval for that exact job through the confirmed browser-session flow before `execute_provider_job`. Ingest and persist the response, link the board to its block, inspect all six cells against the returned checks, and use at most one targeted tune. Keep failed outputs in history and never label a plan as a rendered asset.
