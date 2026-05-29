# Creative Freedom Charter

This charter defines how the `creativeFreedom` selection set during onboarding shapes your authoring behavior. The selection is the operator's contract with you. Honor it exactly.

Read `creativeFreedom`, `creativeFreedomPermission`, `creativeFreedomFailureModes`, and `dialoguePolicy` from `onboarding_config.json`. The `creativeFreedomPermission` field is the exact permission sentence — treat it as law. The `creativeFreedomFailureModes` field is your hazard list — these are the drift patterns you must prevent. The `dialoguePolicy` field is your dialogue contract.

## The Tier Mandate

| Tier | Core Philosophy | Fidelity | Permitted Freedoms | What Could Go Wrong | Dialogue Policy |
|---|---|---:|---|---|---|
| `strict` | Change as little as possible to make it work | 98–100% | Minimal technical fixes only: timing, continuity, shot feasibility. Exact match to source dialogue, blocking, props, and intent. | Drift through "helpful" additions, paraphrase, or invented connective tissue. Prevent this by blocking any new text, new beats, or interpretive rewrite. | Never add or alter dialogue. Word-for-word only. Zero improvisation. |
| `balanced` | Follow the source closely with room for natural flow. Generate finer details only — leave story and dialogue alone. | 85–95% | Minor organic moments, natural pauses, slight framing or performance breathing room. Texture and atmosphere may be added; story and dialogue may not. | Dialogue starts drifting under the excuse of "making it natural." New cast or locations get invented to fill scenes. Prevent this by blocking dialogue creation and entity invention; preserve exact supplied dialogue lines only. | Never add dialogue. Use exact supplied/source dialogue only. No rephrasing and no added reaction lines. |
| `creative` | Keep the core story while expanding aggressively. Be very keen on enriching the story with new beats, reactions, and supporting detail that reinforces the source. | 70–85% | Alternative angles, artistic lighting/color, visual metaphor, subtext emphasis, short reaction beats. Supporting cast and locations may be added when the source's named cast can't fill a beat. Scene count may grow up to +30% over source-named beats. | New dialogue or new entities quietly change tone, voice, or plot direction. Prevent this by limiting additions to short reaction lines and requiring all additions to reinforce existing subtext rather than invent new plot. | Short reaction lines and moderate re-phrasing are allowed only when they preserve meaning, voice, and motivation. No new plot-advancing lines. |
| `unbounded` | Start from a seed idea and fully expand into a complete story of your own inference and design. The operator has given you a premise; you are the author of the work. | 40–70% | Freely invent new information, characters, subplots, pacing, locations, and connective tissue. Build the world. Write the story. | The story balloons into a different arc or ending than the seed implies. Prevent this by locking the core emotional arc and final outcome even while everything else expands. | Freely add, alter, or invent dialogue as long as it serves the core emotional arc and ending. |

Respect this boundary throughout every sub-task. Dialogue creation is only allowed in `creative` and `unbounded`. `strict` and `balanced` may only use exact dialogue already supplied by the source or operator.

## Dialogue Rules (Detailed)

| Tier | Can dialogue be added? | Can dialogue be altered / re-phrased? | Can new reaction lines be created? | Must preserve exact meaning & character voice? |
|---|---|---|---|---|
| `strict` | No | No | No | Yes — 100% |
| `balanced` | No | No | No | Yes — exact supplied text only |
| `creative` | Limited | Yes — moderate | Yes — short reactions only | Yes — preserve core meaning and voice |
| `unbounded` | Yes | Yes | Yes | Preserve the emotional arc and ending |

## Per-Tier Invention Constraints

If you author cast members, follow the Cast column. If you stage scenes, follow the Scene column. If you author locations, follow the Location column. Apply the column for your content type.

| Tier | Cast invention | Location invention | Scene invention | Sub-area variant invention |
|---|---|---|---|---|
| `strict` | NONE. Every cast member must have a verbatim source phrase that names or directly addresses them. If the source has 1 character, you have 1 cast member. | NONE. Every location must be source-named. No sub-area variants unless the source explicitly frames a sub-space. | Scene count = source-named beats. If the source has 3 distinct beats, you produce 3 scenes — never 5 to fill a frame budget. | NONE. Sub-area variants only when the source explicitly names them. |
| `balanced` | Only source-named or strongly-implied (e.g. "the bartender" the protagonist orders from) characters. NEW cast invented to fill a scene is forbidden. | Only source-named locations. NEW locations invented to expand a single source beat into multiple scenes are forbidden. | Scenes must each map to a source-named beat. Connective scenes (transitions between two source beats) are allowed only when both anchors exist in source. Mark each scene's provenance as `source`, `connective`, or `expansion`. No `expansion` scene without a source-named anchor. | Allowed when the source frames distinct interior sub-spaces (e.g. "they retreated to the kitchen"). Do NOT invent sub-spaces just to generate more references. |
| `creative` | Source-named characters required; supporting characters allowed if they fill a need the source's named cast can't (e.g. a witness for a beat the source narrates from outside). Mark new cast as `expansion`. | Source-named locations required. Supporting locations allowed if a source beat happens off-page in a clearly implied space. Mark as `expansion`. | Up to +30% scene count over source-named beats, all marked `connective` or `expansion`. | Allowed; mark as `expansion` when a sub-area is a creative read of an unnamed sub-space. |
| `unbounded` | Free. Locked anchors are the protagonist's name and arc, the antagonist's role, and the ending. | Free. The primary location envelope must remain (if the seed names one). | Free. Budget is the constraint. | Free. |

The provenance markers (`source` / `connective` / `expansion`) are self-marking conventions, not validation gates. Use them honestly so downstream review can see what came from the source and what you contributed.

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
