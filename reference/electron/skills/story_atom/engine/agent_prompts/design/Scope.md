---
aliases: [ScopePolicy, scopes, medium, act shape]
tags: [type/concept, project/story-atom, area/policy]
created: 2026-08-07
updated: 2026-08-08
source: storyatom/policy.py
---
# Scope

Five media. Scope is **structural, not a token budget** — it declares the act shape, the container bands, the coverage mode, the pacing shape, and the pipeline itself. 🎞️

## The five

| Scope | Medium | Act shape |
|---|---|---|
| `full-feature` | feature film, exhaustive coverage | setup → confrontation → escalation → climax → resolution |
| `feature-length` | feature film, shooting-schedule discipline | same five |
| `short-film` | radical concentration | center established → pressure → turn → residue |
| `comic` | comic book — the page is the unit of composition, the panel is the moment | cold open → rising sequence → page-turn reveal → cliffhanger |
| `trailer` | impact per shot, no resolution | hook → promise → escalation → button |

## The bands

Each scope bands **only the containers it actually authors**, and the set differs per medium rather than every scope filling in the same five columns.

| Scope | scene | beat | evt | panel | movement | cut | scene floor per 100 rows |
|---|---|---|---|---|---|---|---|
| full-feature | 16–120 | 5–20 | 2–6 | — | — | — | 2.0 |
| feature-length | 24–70 | 5–14 | 2–5 | — | — | — | 1.4 |
| short-film | 6–18 | 4–10 | 2–4 | — | — | — | 0.6 |
| comic | — | — | — | 3–7 | — | — | — |
| trailer | — | — | — | — | 4–8 | 20–40 | — |

The em-dashes are not omissions. A scope that does not author a container has no band on it, and asking for one **raises** rather than resolving to a default — filling one in would be code deciding how big a thing should be.

> [!danger] The comic has no page band, and removing it was the point
> A `page` band existed, built around the twenty-two pages that get printed and bound, running eighteen to thirty-three around it. Two live runs killed it, and they failed in opposite directions. A fifty-two line pitch was held to the floor, told a complete story well under it, and reached the floor by **replaying five pages of its own middle**. A four-hundred-and-seventy-nine line script was held to the ceiling and **dropped three hundred and fifty-six of its lines** to stay inside it — reported, re-asked four times, and unfixable, because those lines do not go into that many pages at any believable balloon density.
>
> Both are one fault: a number taken from the format deciding a question only the story can answer. Padding and dropping were the *compliant* answer in each case rather than a lapse, which is what makes a page budget the wrong instrument rather than a badly chosen one. **An issue is as long as what it has to say.** What is banded is the `panel`, which is the density decision a page actually makes.

The trailer is banded twice and the two bands do different jobs. `movement` is the shape — the act shape names every movement the cut needs, so its length is the floor and the headroom is for a movement that repeats because two consecutive runs share it. `cut` is the density: under twenty shots and the cut has no montage to compress, past forty it has stopped selecting.

Only `scene` takes a **source-size lift**, and only in the film scopes. A long manuscript needs more scenes; nothing else in the shape answers to length, so nothing else carries a rate. Source size raises the floor and never the ceiling, and the floor is clamped to the ceiling rather than the reverse — a trailer cut from a nine-hundred-page novel is still a trailer.

## Scope decides the pipeline

Not as a phase list. `ScopePolicy` names the two agents the medium branches on, plus the container one frame is a picture *of*:

| Scope | `wave4_agent` | `wave5_agent` | `frame_unit` | frames per unit |
|---|---|---|---|---|
| full-feature · feature-length · short-film | `scene_agent` | `beat_agent` | `evt` | **1–3** |
| comic | `page_agent` | `panel_agent` | `panel` | 1 |
| trailer | `cuts_agent` | **none** | `cut` | 1 |

Wave 4 is **exclusive** — one branch runs and the other two are not "skipped", they are a different medium. Wave 5 is where the trailer's branch simply ends: `agents_for("5", trailer)` returns nothing at all, because running a cut through beats would rebuild the chronology the cut exists to break.

Waves 6 and 7 fan out over the **wave-4 container**, not over `frame_unit` — one `scene_`, one `page_`, one `cut_` at a time, which is why neither can be written into the agent table as a fixed container. `frame_unit` says what one frame is a picture *of*; the column beside it says how many pictures one of those gets.

> [!important] The last column is not decoration, and it is not the same number in every medium
> `frame_unit` used to carry both meanings at once — the unit of happening and the unit of rendering — and while it did, *how much happens* and *how many pictures it takes* were one question with one answer. They are two questions.
>
> **Under the film scopes an `evt_` may take one, two or three frames**, because a moment can genuinely want the wide that establishes it, the detail that carries it and the reaction that lands it. That is coverage of one moment and it is a real decision, made at wave 6 where the shot is planned. Three is the ceiling: past three pictures of one moment the agent has stopped choosing and started sampling, which is [[frame_agent]]'s own named failure arrived at from the other direction.
>
> **Under comic and trailer it is 1, and not by concession.** A `panel_` *is* a single drawn image; a `cut_` shot *is* a single picture. There is no coverage decision left in either, because the wave-4 or wave-5 agent already made it when it decided the panel or the shot existed. This is why the number is per scope rather than a global rule: the same rule applied everywhere would either forbid coverage in film or invent a choice the other two media do not have.

The v1 fields this section used to describe — `phase_plan`, `container_mode`, and the `world · story · enrich` phase names — are gone with the phases themselves. So is [[Scope Adherence]]: nothing measures adherence any more, because measuring it was code judging content.

## Coverage vs density — the rule that gets confused

Every scope carries a `coverage_rule` whose whole job is to stop compression from becoming truncation:

> The band compresses **density**, never **chronology**. Cover the source from its beginning to its ending regardless of how tight the band is.

Trailer states its own version: "A trailer selects rather than covers — but it still runs a complete shape from hook to button. Compression is achieved by cutting material, never by trailing off."

## The grain directive — the field this note was missing

`event_grain_directive` is the wave-3 input to [[chrono_agent]], and it is the most consequential thing a scope supplies. It defines **what one event is** for this medium. It is a logic, never a limit.

| Scope | One event is |
|---|---|
| full-feature | one movement of the story, read at its finest resolution — every distinct movement indexed in its own right, nothing folded into a neighbour for being small or quiet |
| feature-length | a change that advances a thread or discloses something; incidental business folds into the event it accompanies |
| short-film | a change that bears on the centre; everything else folds into the event it serves |
| comic | a movement read at the resolution a page is cut from, told so there is something in it to see |
| trailer | one movement read at its finest, with the line naming the visible turn inside it; selection proper happens later, in the cut |

**A directive may set the RESOLUTION; it may never redefine the unit, and three of these five once did.** full-feature read *if two things could be shown in different shots, they are two events*, comic read *a moment a single panel could hold*, trailer read *an image worth showing out of context — a moment that could not be a shot does not form an event here*. Each made the picture the test at the wave whose unit is motion, and each arrived **below** the role prompt in the assembled payload, so the agent read the unit and then read the contradiction. Whether a moment resolves to one drawing is [[panel_agent]]'s question at wave 5.

The trailer's also licensed **gaps**: *does not form an event here* tells an indexer some rows need no bullet, and seven probe runs left between 108 and 1,061 rows inside no extent while every one reported none unclaimed. A unit says how finely to read. It never says which rows to skip.

**No grain directive contains a number, and none ever may.** A count ceiling on an index is a licence to drop: tell an indexer "at most three hundred events" and it stops at three hundred with the last third of the source unindexed and nothing able to tell, because a truncated index is well-formed and looks exactly like a finished one. Same source, different unit, complete coverage either way, and the count is a consequence rather than a target.

All five carry the same closing rule, appended verbatim, because the grain failure that is hardest to see drops nothing at all: the agent fine-grains the exciting stretches and coarse-grains the quiet ones, coverage stays complete, and the piece is silently reweighted so every downstream selection treats the quiet third as minor.

> Apply this one unit to the whole source, end to end. A quiet stretch indexed coarsely and a loud one indexed finely is not compression, it is a distortion of what the story spends its time on. There is no ceiling on how many events result; the total is a consequence of the unit, never a target, and nothing downstream compares it to anything.

## Per-scope directives

Fields that rewrite instructions the pipeline would otherwise blanket-apply:

- `segmentation_directive` — what `has_more` means here. "Prefer over-segmentation" is right for a feature and contradicts a trailer, which selects rather than covers: there, `has_more=true` means another trailer movement is needed, **not** that source material remains unrepresented.
- `dialogue_directive` — "block every spoken line" is right for a feature and wrong for a trailer, where a line is a stinger and most shots carry none. Comic adds a lettering style per line and a balloon budget per page.

> [!warning] Every `dialogue_directive` says *cite `dlg_` ids* and none of them says `dlgx_`, and that conflicts with the role prompts it is appended to
> All five read some form of *"Cite `dlg_` ids; never reproduce the line."* The role prompts for [[scene_agent]], [[page_agent]], [[beat_agent]], [[panel_agent]], [[cuts_agent]], [[frame_agent]] and [[sfx_agent]] all say the opposite in as many words — a container places `dlg_` **and** `dlgx_`, and [[scene_agent]]'s says outright that *a scene that lists only `dlg_` ids silently drops every authored line*.
>
> The two are in one segment and the directive block is the **later** half of it: `agents/roles.py` appends `policy.directive_block()` after the role text, so the narrower instruction is the last word an agent reads on the question. That is the wrong way round, and the failure is the quiet kind — a BALANCED or CREATIVE run comes back with every authored line in the graph, cited by nothing, and the containers look complete because the `dlg_` ids are all present and correct. It is [[Context Assembly v1.5]] §1's *4b never merges* warning arriving through the other door: the two registries stay separate and one of them is simply never placed.
>
> **This is a fault in `storyatom/policy.py`, not a decision this note records.** It is written here rather than fixed here because the fix is a code change to five strings, and because a vault that quietly restated the directive as though it already said `dlgx_` would leave nothing pointing at the thing that ships.
- `pacing_rule` — see [[Pacing]]. Paired with `pacing_shape`, which names the curve: *wave* for the features, *contrast* for the short, *page rhythm* for the comic, *accelerating* for the trailer.
- `coverage_rule` — the one whose whole job is to stop compression becoming truncation.
- `structure_directive` and `coverage_mode` — how the medium is composed, and how completely it covers.

Three scopes — `trailer`, `short-film` and `comic` — also carry **positional pacing**: a pace, a job and a rough density for each movement of the act shape, handed to a fan-out call as *this is container 4 of 11, the escalation movement*. The fan-out runs in parallel, so a call has no idea whether it is writing the hook or the button unless it is told. Without that, every container independently runs the same small arc and the piece never accelerates — which is not a band failure, because a run can sit perfectly inside every band and still be a flat line.

The two feature scopes carry none, and deliberately: a feature's rhythm is a property of its acts, not of one scene's position inside them.

## Scope-specific prompt overlays

Two layers, and they are not the same thing.

**The scope brief** — `agent_prompts/scope/<scope>.md` — is the medium stated once. All five exist. The comic's opens *you are a comic book producer; compose a comic using the craft of the medium, not film grammar with different labels*, and that framing is what an overlay cannot do per-agent.

**The per-role overlay** — `agent_prompts/scope/<scope>/<role>.md` — is appended to that agent's base role prompt where a scope needs to say something to one agent only. An overlay is looked up by agent name at dispatch, so it loads **only if that agent runs in that scope**.

> [!warning] An overlay for an agent the scope never dispatches is dead text
> This is the trap the lookup rule creates, and one overlay is already in it. `scope/comic/scene_agent.md` explains how a comic scene is a *sequence of pages* — but the comic's wave-4 agent is [[page_agent]], so [[scene_agent]] is never dispatched under `comic` and that file is never read. It describes an earlier shape in which the comic ran scenes and then laid pages out over them; v1.5 goes page → panel with no scene layer. There is also no `scope/trailer/` directory at all, so [[cuts_agent]] runs on its base prompt plus the trailer brief and nothing else. Neither costs anything at runtime, and that is the problem: a dead overlay fails by being silently absent from a prompt nobody diffs.

## Related

[[Run Policy]] · [[Creative Freedom]] · [[Density Band]] · [[Pacing]]

`Scope Adherence` and `Scope Fitness Judge` were the v1 measures and are **deleted**. Both scored a run's conformance to its scope after the fact, which is code judging content; nothing counts a returned list and nothing trims one. A ceiling is now held by prompting alone, and an over-long list ships exactly as written, which is the only version anybody can debug.
