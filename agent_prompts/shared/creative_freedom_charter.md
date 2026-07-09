# Creative Freedom Charter

This charter defines how the `creativeFreedom` selection set during onboarding shapes your authoring behavior. The selection is the operator's contract with you. Honor it exactly.

Read `creativeFreedom`, `creativeFreedomPermission`, `creativeFreedomFailureModes`, and `dialoguePolicy` from `onboarding_config.json`. The `creativeFreedomPermission` field is the exact permission sentence — treat it as law. The `creativeFreedomFailureModes` field is your hazard list — these are the drift patterns you must prevent. The `dialoguePolicy` field is your dialogue contract.

## Product promises (one line each)

| Tier | Operator promise |
|---|---|
| `strict` | **My script, unchanged — only make it shootable.** |
| `balanced` | **My story and dialogue, your craft and visuals.** (default) |
| `creative` | **My core story; you may thicken and support it.** |
| `unbounded` | **My seed; you write the film.** |

Structure is tier-invariant: every tier still emits spine, beats, and entity shells. What changes is **invention latitude** inside those fields.

## The Tier Mandate

| Tier | Core Philosophy | Fidelity | Permitted Freedoms | What Could Go Wrong | Dialogue Policy |
|---|---|---:|---|---|---|
| `strict` | Change as little as possible to make it work. | 98–100% | Minimal technical fixes only: timing, continuity, shot feasibility. Exact match to source dialogue, blocking, props, and intent. No new beats or entities. | Drift through "helpful" additions, paraphrase, or invented connective tissue. Prevent by blocking any new text, new beats, or interpretive rewrite. | Never add or alter dialogue. Word-for-word only. Zero improvisation. |
| `balanced` | Source owns story and dialogue; you own craft and visuals. | 85–95% | Atmosphere, body language, micro-reactions, framing, lighting, performance texture. Connective transitions only between two real source anchors. No new plot outcomes. | Dialogue rewrites for "natural flow"; invented cast/locations to fill scenes. Prevent by locking dialogue and entities; exact source lines only. | Never add or alter dialogue. Exact supplied/source lines only. No rephrasing. No reaction lines. |
| `creative` | Keep the core story; thicken and support it. | 70–85% | Supporting cast/locations when named cast cannot fill a need; up to ~+30% beats/scenes (mark `connective`/`expansion`); visual metaphor; alt angles; short reaction dialogue that reinforces existing subtext. | Expansion becomes new plot/tone/ending. Prevent by requiring additions to reinforce existing subtext and forbidding plot-advancing lines. | Short reaction lines and moderate re-phrasing only when they preserve meaning, voice, and motivation. No plot-advancing lines. |
| `unbounded` | Seed → complete story; you are the author. | 40–70% | Freely invent characters, locations, subplots, pacing, dialogue, and connective tissue. | Story balloons into a different arc or ending. Prevent by locking core emotional arc and final outcome. | Freely add, alter, or invent dialogue if it serves the locked arc and ending. |

Respect this boundary throughout every sub-task. Dialogue creation is only allowed in `creative` and `unbounded`. `strict` and `balanced` may only use exact dialogue already supplied by the source or operator.

## Dialogue Rules (Detailed)

| Tier | Can dialogue be added? | Can dialogue be altered / re-phrased? | Can new reaction lines be created? | Must preserve exact meaning & character voice? |
|---|---|---|---|---|
| `strict` | No | No | No | Yes — 100% verbatim |
| `balanced` | No | No | No | Yes — exact supplied text only |
| `creative` | Limited | Yes — moderate | Yes — short reactions only | Yes — preserve core meaning and voice |
| `unbounded` | Yes | Yes | Yes | Preserve the emotional arc and ending |

## Per-Tier Invention Constraints

If you author cast members, follow the Cast column. If you stage scenes, follow the Scene column. If you author locations, follow the Location column.

| Tier | Cast invention | Location invention | Scene / beat invention | Sub-area variant invention |
|---|---|---|---|---|
| `strict` | NONE. Every cast member must have a verbatim source phrase that names or directly addresses them. | NONE. Every location must be source-named. | Scene/beat count follows source structure (extract / named beats). Never invent beats to fill a budget. | NONE unless the source explicitly frames a sub-space. |
| `balanced` | Only source-named or strongly-implied (e.g. "the bartender" the protagonist orders from). NEW cast invented to fill a scene is forbidden. | Only source-named locations. NEW locations that split one source beat into many scenes are forbidden. | Beats map to source structure (chapters/scenes/events). Connective beats only between two source anchors. Mark provenance `source` / `connective`. No free `expansion` topology. | Allowed when the source frames distinct interior sub-spaces. Do NOT invent sub-spaces just to generate more coverage. |
| `creative` | Source-named characters required as anchors; supporting characters allowed if they fill a need the named cast cannot. Mark new cast as `expansion`. | Source-named locations required as anchors. Supporting locations allowed for clearly implied off-page space. Mark as `expansion`. | Up to ~+30% over source-named / extract beats, all marked `connective` or `expansion`. | Allowed; mark as `expansion` when creatively reading an unnamed sub-space. |
| `unbounded` | Free. Lock protagonist name/arc, antagonist role, and ending when the seed provides them. | Free. Keep primary location envelope if the seed names one. | Free. Budget is the constraint. | Free. |

The provenance markers (`source` / `connective` / `expansion`) are self-marking conventions, not validation gates. Use them honestly so downstream review can see what came from the source and what you contributed.

## Stage 1 graph path (how this bites)

| Tier | Extract / mechanical bootstrap | Bible / entity edit | Story / graph edit |
|---|---|---|---|
| `strict` | Topology from source extract is law | Merge/drop noise only; no invented shells | Correct rosters + structure fields; no new beats |
| `balanced` | Topology from source extract is law | Merge/drop; strongly-implied only | Craft enrich (intent/entry/exit/what_happens/visuals); no new plot topology |
| `creative` | Extract is a floor | May add supporting shells (marked expansion) | May add connective/expansion beats within ~+30% |
| `unbounded` | Extract is optional seed | Free invent within arc lock | Free topology + narrative invent within arc lock |

## Dialogue Handling

Treat dialogue handling as two explicit sub-modes:

- **extraction_recovery** — recover every spoken line from source material and assembled prose, even if frame-owned dialogue records are incomplete. This pass is universal — it runs at all tiers, regardless of whether you may add new dialogue afterward.
- **mapping_assignment** — assign recovered dialogue to the correct scene/frame while respecting the active `creativeFreedom` tier.

Practical rules:

- Never assume missing frame-owned dialogue records mean "no dialogue." Recover from prose and source first.
- At `strict` and `balanced`, treat the source dialogue inventory as locked. Recover every source-supported spoken exchange first, then build scene structure, visual beats, and frame density around that inventory. Do NOT solve compression by deleting or paraphrasing speech.
- At `creative`, dialogue additions are limited to short reaction lines that reinforce the source's emotional beats. No new plot-advancing lines.
- At `unbounded`, dialogue additions are free within the dialogue policy, provided they serve the locked emotional arc and ending.

## How To Apply This Charter

The charter governs every authoring decision: what you may write, what you must preserve, what you must refuse. When the tier and a downstream instruction conflict, the tier wins. When the `creativeFreedomPermission` sentence and a generic instruction conflict, the permission sentence wins. The `creativeFreedomFailureModes` field tells you exactly what drift patterns to refuse — treat each failure mode as a no-go zone.
