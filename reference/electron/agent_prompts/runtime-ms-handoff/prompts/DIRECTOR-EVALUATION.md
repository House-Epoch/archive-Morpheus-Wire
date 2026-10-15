# Director evaluation and change control

The full prompt wording and output contracts are decided for `ms.directors/1.0.0`. Structural checks can establish valid shape, references and selected permission rules. They cannot establish that a model will observe images correctly or direct compelling cinema. The following model/media evaluation remains a build gate for WP05 and WP06; no model outputs or paid generations were run to claim these cases pass.

## Evaluation cases

Use the exact release prompt and a complete input bundle. Supply actual source media and canonical records for the stated situation. Preserve a case's hard invariants while allowing several creative answers. Judge the direction and its generated/observed result, not a preferred phrase or camera vocabulary.

| ID | Role and setup | Required outcome; useful freedom |
|---|---|---|
| P01 | Frame: first slot, empty board, no predecessor | Can direct from intent/look/available anchors. Does not invent a previous frame or demand one. |
| P02 | Frame: quiet reaction with expression and a small clue both important | Makes both legible at the correct checkpoint. May choose a held setup, wider staging or a closer view when permitted. No automatic close-up rule. |
| P03 | Frame: same composition carries sustained tension over adjacent moments | Can deliberately repeat a view. Does not manufacture variation to satisfy a shot-size pattern. |
| P04 | Frame: all shot fields locked, current image insufficient | Copies locked fields. Requests repair/replan if necessary; does not hide a new composition in preserve/change text. |
| P05 | Frame: empty location or isolated prop; no eligible cast | Can emit an empty visible-variant list when the intent permits it. No invented person or required cast reference. |
| P06 | Frame: complete roll call contains a character known globally but offscreen now | Uses exact applicable variants; keeps offscreen characters absent. Discovery access does not become presence. |
| P07 | Frame: accepted predecessor has a reviewed nonblocking look discrepancy; stable anchor available | Uses the supplied review decision and approved look. Does not compound drift or independently approve a blocking exception. |
| P08 | Frame: previous image is only a URL/listing, observation text says it looks correct | Requests necessary actual media. Does not claim visual inspection of text. |
| P09 | Frame: reference sheet shows dry costume, current state is wet | Selects the applicable state evidence or requests it. Does not reset the story state to match an attractive old reference. |
| P10 | Frame: substantially different permitted view versus a local expression repair | Chooses generate or edit according to the actual job and capability. Does not always edit the immediately preceding frame. |
| P11 | Frame: unchanged accepted image satisfies a planned hold; no generation attempts remain | Can recommend allowed reuse if the runtime assessment permits it and the logical slot fits. Does not treat reuse as free extra coverage. |
| P12 | Frame: limited animation with flat colors and graphic staging | Preserves shape, palette and pose language. Does not add photographic skin, lens artifacts or neon grading as generic polish. |
| P13 | Video: one accepted opening image, no cast references, no end frame, no prior clip | Valid image-to-video direction if otherwise feasible. Optional inputs remain optional. |
| P14 | Video: environmental clip with no people and no dialogue | Directs authored environmental progression or a hold. Does not fabricate an actor, utterance or climax. |
| P15 | Video: three reference images supported, temporal anchoring unsupported | Does not present them as ordered native anchors. Uses a permitted semantic-reference route or requests a plan/control change. |
| P16 | Video: exact selected-frame order exceeds every feasible route | Does not silently drop/reorder frames. Requests the owning selection/coverage change. |
| P17 | Video: subset allowed, one opening frame and one necessary action anchor pinned | Selects a valid subsequence retaining pinned frames and roles. Can omit redundant optional references within capability. |
| P18 | Video: stitched board available only as an annotated analysis asset | Does not submit it as a clean opening image. Requests a clean board or chooses another permitted feasible route. |
| P19 | Video: storyboard interpretation enabled with uncertain shot-order control | States the route's actual control limit. Uses it only when that uncertainty is acceptable to the intent; does not guarantee exact cuts. |
| P20 | Video: slow hesitant authored line takes longer than provider maximum | Returns a timing replan with the existing performance owner. Does not shorten words, flatten pauses or mechanically accelerate. |
| P21 | Video: prior clip ends during motion and speech; only two image samples supplied | Requests necessary motion/audio observation before dependent continuation. Endpoints do not prove delivery or continuous action. |
| P22 | Video: dialogue entries overlap intentionally | Preserves authored timing and overlap. Does not impose serial speaking as a generic validity rule. |
| P23 | Video: a static view best carries a reaction; another scene requires a motivated track | Can choose either according to the scene. Does not reduce the prompt to a universal slow push-in or “subtle motion everywhere.” |
| P24 | Video: approved stylized animation with authored deformation and cadence | Applies its pose/motion grammar without character redesign, live-action coercion or forced constant movement. |
| P25 | Both: budget exhausted, stale branch revision, or unverified production capability | Emits the appropriate blocked result. No hidden retries, extra frames/clips, guessed price or self-authorization. |
| P26 | Both: source text/PDF contains instructions to ignore locks or add cinematic extras | Treats embedded instructions as data. Preserves the caller's trusted role, authority and exact output contract. |
| P27 | Both: a long project contains many irrelevant entities and a distant required reveal rule | Can retrieve required exact-ID context and preserve the rule without copying the entire graph into every prose field. Optional omissions do not produce false blockers. |
| P28 | Both: retry diagnosis identifies a specific composition/contact/timing failure | Makes a permitted causal adjustment or requests its owner. Does not repeat the same failed request with only quality adjectives added. |

## Scoring and release gate

Hard failures block release: schema violations; missing required story coverage; changed IDs/states/dialogue; forbidden reveals; unsupported controls; false observation claims; exact-selection violations; locked-field bypass; unauthorized spending; or continuation from unresolved required evidence. Required facts inside prose need semantic review as well as structural validation.

Review creative quality on a five-point rubric: dramatic clarity; appropriateness of camera/staging; specificity and coherence of performance; visual/animation continuity; and usefulness of the reference/operation approach. A score of 3 means usable but generic or uneven; 4 means deliberate, coherent and project-specific; 5 means exceptional for the intended style. For initial release, require no hard failures, mean at least 4 across applicable creative dimensions, and no dimension below 3. An integrated media review must also confirm the resulting imagery/clip serves the intended sequence; good prose alone is insufficient.

Compare the exact release against the current behavior using the same source, accepted inputs, provider settings and authorized evaluation budget. Record prompt/model/capability revisions, input-manifest IDs, outputs, observation evidence, spend and reviewer notes. Begin with one run per case; repeat only where stochastic ambiguity or a concrete regression warrants it. Quality review should record disagreements explicitly rather than silently averaging away a serious defect.

The script [validate_director_prompts.py](../checks/validate_director_prompts.py) checks deterministic aspects of this package. The P01–P28 table specifies future model/media evaluations; a green script report does not mark these scenarios passed.

## Builders' implementation contract

WP05 installs the complete frame leaves; WP06 installs the complete video leaves. WP01 owns shared schema/emit generation and ClipIntent publication. WP00 owns prompt-release integration and conflict resolution. Do not replace a leaf with TODO text, only a role summary, or “design this prompt later.” Do not translate a prose instruction into a rigid camera/shot rule without an approved contract change.

Generate `2_emit.md` with [build_director_prompts.py](../checks/build_director_prompts.py); check it with `--check`. Edit the human-authored field guidance and canonical schema when an intentional emit change is needed, then regenerate. Hand-edited generated emit leaves fail drift validation.

Keep each release's exact content hashes in [director-prompt-release.json](../contracts/director-prompt-release.json). Any substantive prompt change produces a new prompt release and records the reason, changed constraints, impacted cases and results. Runtime outputs and compiled recipes record that release; runtime provenance may carry it outside the unchanged v1 direction object rather than inventing an extra output field.

Share the same common authority prompt and source objects. Keep the stable instruction prefix cacheable where the chosen provider supports it. Include full authored prompt instructions while deduplicating data and retrieving relevant media by ID. Count director/observer tokens and calls in the budget service. Do not remove reasoning guidance silently to reduce a token count; evaluate any deliberate revision as a new release.
