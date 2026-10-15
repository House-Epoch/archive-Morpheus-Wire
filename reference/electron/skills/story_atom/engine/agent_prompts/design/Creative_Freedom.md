---
aliases: [FreedomPolicy, freedom tier, strict balanced creative]
tags: [type/concept, project/story-atom, area/policy]
created: 2026-08-07
updated: 2026-08-08
source: storyatom/policy.py
---
# Creative Freedom

Three tiers. How far the pipeline may travel from the source. 🎚️

| | STRICT | BALANCED | CREATIVE |
|---|---|---|---|
| `density_multiplier` | 0.8 | 1.0 | 1.3 |
| invent entities | no | yes | yes |
| author dialogue | **wave 3.2 is not called** | yes, where the story turns on it — see the per-stretch table below | yes |
| invent atmosphere | no | yes | yes |
| source authority | source is **law** | source is **scaffolding** | source is a **seed** |

> [!warning] `excerpt_pad` was a v1 knob and v1.5 has no equivalent
> This table used to carry an `excerpt_pad` row — **3** lines of source either side of a cited excerpt for STRICT, 1 for BALANCED, 0 for CREATIVE, a wider window for the tier that leans hardest on the source. It belonged to v1's excerpt machinery (`storyatom/ingest/excerpts.py`, deleted; the v1 note is [[Excerpt Coordinates]]), which ranked and padded source windows by relevance — and that is the thing [[Pipeline v1.5]]'s constraint 1 forbids by name: slicing may assemble a payload from declared graph position and may **not** rank by relevance, similarity-search, summarise to fit or "smart" trim. A per-tier pad is code deciding how much source an agent is allowed to see.
>
> It is moot besides. Segment 2 hands every agent the **normalized source whole** and they cite into it by coordinate, so there is no window to widen: `_slice()` in `storyatom/waves/runner.py` cuts no source rows at all. `FreedomPolicy` carries `tier`, `density_multiplier`, `may_invent_entities`, `may_invent_atmosphere`, `dialogue`, `source_authority`, `failure_mode`, `prevention` and `directive`. Nothing about padding.

## Dialogue is decided per stretch of source, not per run

A single flag cannot express "may reword a line for delivery but must not add one", and a matrix of four flags still cannot express the thing that matters most: **the permission depends on what the source does in the stretch you are looking at — and, where it narrates, on whether the story turns on words there.** So the rule is one table, with the case attached to every row.

| The stretch you are looking at | STRICT | BALANCED | CREATIVE |
|---|---|---|---|
| the source **quotes** lines here | no call | reword for delivery only — the meaning must hold exactly | reword freely |
| it **narrates a turn the story stands on**, and that turn happens in speech | no call | **author it** | author it |
| it **narrates** anything else — travel, company, work, weather | no call | **nothing** | author if it earns a scene |
| a reaction nobody is described as giving | no call | no | yes |
| the source **quotes** lines here — add a line to that exchange | no call | **no** | yes |
| fidelity, overall | word-for-word; zero improvisation | light rewording for delivery only | free to author, but voice and the ending stay fixed |

Pick the row **per stretch of source**, never once for the whole run. The tier is fixed for the run; the row is not.

> [!note] The first four rows are the shared core, copied rather than paraphrased
> They are the table [[dlgx_agent]]'s role prompt prints, row for row and word for word. This doc asserts the renderings must not drift apart, so it does not get a shape of its own — and they had already drifted into three shapes carrying the same values, which is how a rule acquires two readings while every value still agrees. STRICT reads **no call** rather than *no* because that is the more precise answer and the whole STRICT verification argument rests on it: the wave is never run, `dlgx_` stays empty, and the emptiness is what gets checked. *No* would describe an agent that ran and declined, which is the one thing that cannot be told apart from an agent that ran and drifted.
>
> The core was three rows until a live run split the narrated one in two. Rows two and three are both narrated prose and they are **not the same case**, and a table that offers only *narrates* invites a reader to answer for both at once — which is exactly what happened, always in the permissive direction. See [[#The answer no field holds: how much, and on what grounds]].
>
> The last two rows are `DialoguePolicy` fields the role prompt has no use for, and extra rows are fine where a different answer in a shared row would not be. `add` reaches that agent folded into *reword only*, since an agent gated out of the run cannot add a line; it is spelled out here because the section below turns on `add: False` sitting beside `author_narrated: where_the_story_turns`. `fidelity` is not addressed to that wave at all — `matrix()` prints it in segment 7 to **every** agent, which is also why it is the one row whose STRICT answer is a standard rather than *no call*.

The narrated rows are where a model goes wrong, and it goes wrong in both directions. The floor has not moved: **a scene the source narrates in prose is a scene whose dialogue has not been written down yet, not a scene that is silent** — and under BALANCED, *may not add lines* still governs a stretch that already has lines. What that sentence never carried is the ceiling, which is why the row split: **narration is not by itself a gap, and most of a story is not a turn.** Both ends are argued together below.

### The narrated case is its own field, and a vocabulary rather than a flag

`DialoguePolicy` in `storyatom/policy.py` carries **five** fields, and the fifth is that case.

Four of them — `add`, `reword`, `add_reactions`, `fidelity` — are columns of one question: *given an exchange the source already wrote down, what may be done to it.* Widening that matrix by a column would have made the narrated case a fifth thing you may do to an exchange, and there is no exchange — nothing to add to, nothing to reword, nobody to react. So it is a separate field answering a separate question — *given a moment the source only narrated, may lines be written for it, and for which moments* — and it is `author_narrated`:

| | STRICT | BALANCED | CREATIVE |
|---|---|---|---|
| `author_narrated` | `never` | `where_the_story_turns` | `freely` |

> [!failure] It shipped as a boolean, and the boolean is what produced 568 lines against 413
> The field was `author_when_source_is_silent: bool` — `False` for STRICT, `True` for the other two. A boolean can only ask *is the source quiet here*, which is a question about the **form** of the stretch, and on a novelised source the answer is yes almost everywhere. BALANCED does not sit at either end: it writes where the **story** requires the words and nowhere else, and that is a third value, not a softer reading of the second. `AUTHOR_NARRATED` holds the three — `never` · `where_the_story_turns` · `freely` — and `DialoguePolicy.__post_init__` raises on anything else, so a typo cannot fall through to a directive nobody wrote.

> [!important] Two fields are what let BALANCED say *no* and *author* at once
> BALANCED is `add: False` **and** `author_narrated: where_the_story_turns`. Those only look like a contradiction while they are one question: the first governs a stretch that already has lines, the second a stretch that has none. Collapsed into a single wider row they could be reconciled only by softening one of them — which is precisely the reconciliation a model was making unaided, and always in the direction of the prohibition.

The doc had argued the case in prose before the code reached it — the section below has said all along that a narrated scene is not a silent one — but the four-field matrix had nowhere to **hold** the answer, so each run resolved it by inference instead of by policy. The fifth field is where the argument finally lives, and it was settled during implementation rather than planned: `DialoguePolicy.directive()` prints `matrix()` under *where the source supplies the lines* and this field under *where the source supplies no lines at all*, each half headed by the case it governs.

It is also read much more widely than the one agent it gates. `directive()` is part of segment 7 on **every** call, so STRICT's `never` arrives at every agent in the pipeline as *leave the moment unspoken and stage it* — the prohibition has to travel that far, because an agent that thinks a narrated scene needs words will supply them in its own namespace, where the empty-`dlgx_` check is not looking. The permissive values travel exactly as far, which is why `where_the_story_turns` states the floor and the ceiling in one breath rather than leaving either to be inferred at read time.

### The contradiction that produced a silent comic

`dialogue_may_add: no` and `may_author_dialogue: allowed` answer *different questions* and used to be printed as bare absolutes two sections apart. On a source that is pure prose, that reads as a flat contradiction — and a model resolving it takes the **bolded prohibition**. That is how a 43-panel comic came back with two lines in it, both captions.

Printing them as one table with the case attached to each row is half the fix, and it is why the rows above are cases rather than permissions. The other half is the field: a rendering that names two cases needs two answers behind it, or the second case is still being inferred at read time. `DialoguePolicy.directive()` emits the two halves in that shape, `author_narrated` supplies the second one, and [[dlgx_agent]]'s role prompt prints the same table again — the three must not drift apart.

### The answer no field holds: how much, and on what grounds

Five fields and every one of them is a **permission**. The four-way matrix answers *may I add a line where the source supplies lines*. `author_narrated` answers *may I write where it supplies none, and for which moments*. Both are answers about a single stretch — and even after the fifth stopped being a boolean, neither of them answers the question that actually decides the size of the output: **how much, and on what grounds.**

That was not an oversight anyone could see until a run made it visible.

> [!failure] The run: 568 authored lines against a source holding 413
> v1.5, **BALANCED**, a novelised teleplay. `dialogue_agent` extracted **413** `dlg_` lines from the source. `dlgx_agent` then authored **568** — more invented speech than the piece contained, on the tier whose whole description is *texture a source, do not replace it*. Every line was individually defensible and the roster had a rule written beside every exchange. Nothing errored. Nothing was over a cap, because there is no cap.

**The cause is a design error in the prompt, not a model failure.** The trigger for authoring was *the source being in prose*. The field behind it was then `author_when_source_is_silent`, and it read its condition off the **form of the source**: is this stretch narrated rather than quoted. A novelised teleplay narrates almost everything — that is what the form is — so almost every stretch in the piece tested true, and the agent did exactly what it had been told. A trigger that fires on the shape of the prose fires everywhere a prose source is prose.

So the trigger moved, and the boolean went with it — that is the field now called `author_narrated`, above. It is **story necessity, not source form**, and the test is one question asked per exchange:

> **Does the story turn on something that has to be SAID here?**

A refusal, a bargain, a confession, an order, a name spoken aloud for the first time — those happen in words, and a piece that only narrates them loses the beat. Everything else — travel, company, work, weather, two people simply being somewhere — plays with no lines at all. **Silence is a legitimate finished state.**

> [!important] The floor and the ceiling are one judgment and must always be stated together
> **FLOOR** — a narrated source is not a silent film; a story's turns must be speakable.
> **CEILING** — narration is not by itself a gap; most of a story is not turns.
>
> These are opposite errors, and each end is what stops the other. Delete the ceiling and 413 becomes 568. Delete the floor and forty-three panels come back with two lines in them, both captions. **A document that teaches one without the other produces the other** — which is the entire history of this rule, twice, in both directions. Wherever either end appears, both appear.

That is also why the answer is **not a sixth field**. A permission is a boolean about a case; a proportion is a judgment about a particular stretch of a particular source, and nothing known when the run starts can set it — the same source at the same tier wants lines in one scene and nothing in the next twenty. Nor may it become a cap. There is no expected count, no band, no quota; a number would be the mechanical layer judging content, which [[Pipeline v1.5]] forbids, and an agent handed a target will hit it.

It is recorded instead, per exchange, in the roster [[dlgx_agent]] writes before it writes a line. The verdicts are `refine` · `fill` · `none` · `invent`, and **`none` is the ordinary answer**; the `rule` field beside each has to name the turn and say why it has to be spoken. *"The source narrates here"* is explicitly not a reason to fill — it is the old trigger, restated. Under BALANCED the expectation is a **small fraction** of what `dlg_` already holds, and a roster that fills most of its exchanges is a survey that was not done, legible before a single line exists.

One more thing follows from where the rule is rendered. `directive()` is in segment 7 on **every** call, so the permissive half — *a narrated moment is dialogue that has not been written down* — travelled to every agent in the pipeline. It is true, and on its own it is what 568 lines look like. Whatever renders the silent case has to render both ends of it, in the same breath, for the same reason the table's rows are cases rather than permissions.

Note finally that BALANCED had already declared this failure by name in the table below: *dialogue and incident drift under the excuse of making it feel natural, until the piece is quietly a different story told in the same order.* The tier named the drift precisely and then supplied nothing that bounded it. Naming a failure mode is a guardrail only where something downstream can act on the name.

## One wave is gated by the tier, and only one

Everywhere else the tier is a **directive in segment 7** and the agent decides what to do with it. At **wave 3.2** it decides whether a call is made at all.

> [!danger] Under STRICT, `dlgx_agent` does not run
> Not "runs and returns nothing" — **no call is made**. The `dlgx_` namespace stays empty and that emptiness is how a STRICT run is verified, because an agent that ran and chose to emit nothing is indistinguishable from one that ran and drifted. `RunPolicy.runs_freedom_gated()` is the only place in the system where the tier gates a call.

Above STRICT the wave runs and the tier stops choosing: BALANCED and CREATIVE both call it, and which row of the table above applies is then settled **per stretch of source**, by a roster call that records what the source does across each exchange, and what the story needs of it, before a line is written. The tier is fixed when the run starts; the permission is not, and the amount never was. That mechanism belongs to [[dlgx_agent]] and the argument for it is not repeated here.

Every authored word in a piece lives in `dlgx_`, including a rewording — which is a **new** `dlgx_` carrying `rewords: dlg_0042`, never an edit to the `dlg_`. `dlg_` is what the source said and it does not change. See [[dlgx_agent]] and [[Canon and Naming v1.5]].

## Naming the failure, not just the permission

Every tier's prose sounds reasonable *while it is going wrong*. So each tier declares its own characteristic drift and how to block it — a far stronger guardrail than a list of what is permitted.

| Tier | Failure mode | Prevention |
|---|---|---|
| STRICT | drift through "helpful" additions — connective tissue, paraphrase, interpretive rewrite that each look like an improvement | block any new beat, entity or reworded line; the only addition allowed is staging a shot physically needs |
| BALANCED | dialogue and incident drift under the excuse of making it feel natural, until the piece is quietly a different story told in the same order | texture around the source's spine — motivation, business, transitions — but never a new plot turn |
| CREATIVE | the piece balloons into a different arc and a different ending; invented subplots pull focus off the spine | lock the core emotional arc and the final outcome **first**, then let everything expand around them |

That pattern — describe the way this will go wrong, not only the rule — is one of the more transferable ideas in the system.

## Related

[[Run Policy]] · [[Scope]] · [[Density Band]] · [[Prompt Stack]] · [[dlgx_agent]] · [[dialogue_agent]] · [[Canon and Naming v1.5]]
