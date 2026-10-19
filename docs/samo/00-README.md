# SAMO MASTER SPECS — Story Atom + Morpheus Wire (Story House)

Status: **LOCKED 2026-10-18** by Nik. Generated once from the FigJam board "Story House" › page "Story Atom + Morpheus  Master Plan" (file BKy3xQMQcZ7bjM9f197yai), which stays the North Star. If board and docs disagree, the board wins; regenerate the docs, don't patch piecemeal.

Branch: all rebuild work happens on `samo` in both repos (`storyatom-cloud-mcp`, `morpheus-cloud-mcp`). Railway services get repointed to `samo` for live testing, then merged to `main`. Obsolete pre-plan Morpheus work lives on `archive/pre-samo` — never merge it.

Identical copies of this folder live in both repos (contract rule 6).

| File | What |
|---|---|
| 01-shared-contract.md | Glossary, ownership, handoffs, 14 rules, node forms, deletions, migration, acceptance test |
| 02-level-dag.md | 6 levels / node kinds, born_from, validator, which stage writes what |
| 03-pipeline.md | End-to-end operation incl. GATHER PROJECT COVER |
| 04-media-wiring.md | Every generation type, model routes, pixel specs, sheets |
| 05-skills.md | Frozen skill registry + code-not-prompt list |
| 06-widgets.md | SDK widgets + design direction |
| 07-deployment.md | Railway + Supabase target, build order |
| 08-host-contract.md | Brand /mcp ↔ ChatGPT + Claude, incl. observers |
| 09-repo-ownership.md | Which agent builds what, where |
