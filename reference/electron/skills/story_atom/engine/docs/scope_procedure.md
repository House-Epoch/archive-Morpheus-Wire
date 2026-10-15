# scope_procedure — the specification for the eight overlays `chrono_agent` and `dlgx_agent` are owed

Status: specification, not the overlays themselves. Nothing here is installed. Write the eight
files at the paths named below; edit nothing under `agent_prompts/roles/`.

| Overlay | Path (create the two missing directories) |
|---|---|
| chrono × comic | `agent_prompts/scope/comic/chrono_agent.md` |
| chrono × feature-length | `agent_prompts/scope/feature-length/chrono_agent.md` |
| chrono × short-film | `agent_prompts/scope/short-film/chrono_agent.md` |
| chrono × trailer | `agent_prompts/scope/trailer/chrono_agent.md` |
| dlgx × comic | `agent_prompts/scope/comic/dlgx_agent.md` |
| dlgx × feature-length | `agent_prompts/scope/feature-length/dlgx_agent.md` |
| dlgx × short-film | `agent_prompts/scope/short-film/dlgx_agent.md` |
| dlgx × trailer | `agent_prompts/scope/trailer/dlgx_agent.md` |

`RolePrompts.overlay_path` (`storyatom/agents/roles.py:199-206`) resolves
`agent_prompts/scope/<scope.overlay_dir()>/<agent>.md`, and `overlay_dir()` returns
`prompt_overlay_dir or name`. No scope in `SCOPES` sets `prompt_overlay_dir`, so the directory is
the scope key verbatim: `comic`, `feature-length`, `short-film`, `trailer`. Only `comic/` and
`short-film/` exist on disk today, each holding one file (`scene_agent.md`).

---

## 0 · The form, and why it is not negotiable

Recovered from `985c049` and `8ae1fc2`. Every overlay v1 ever shipped opens the same two lines:

```
## SCOPE OVERLAY — <SCOPE>: a <graph unit> is a <medium unit>

Everything above still holds. What changes is <the one thing>.
```

That is the whole of the form and it is doing three jobs at once. The title line is a **unit
redefinition** — it says what object the agent is actually producing in this medium, which is the
only thing an overlay is for. The second line is a **scoping contract**: it tells the model the
role prompt above is not being amended, so the overlay author is not tempted to restate it. And the
`<the one thing>` clause forces the author to name a single axis of change, which is what stops an
overlay growing into a second role prompt.

The two surviving overlays work because they hold this form. `comic/scene_agent.md` is five
bullets. `short-film/scene_agent.md` is five bullets. Neither is longer than a screen, and
`short-film/scene_agent.md` is the one overlay in the system demonstrably steering its wave — the
short-film branch ran 4 scenes / 21 beats / 87 events against feature-length's 23 scenes on the
same source.

**Length ceiling: eight bullets.** An overlay that needs more than that is a role fork, and forking
the role is a different decision made by a different person.

### Two techniques to carry into every one of the eight

Both recovered, both cheap, both checkable.

1. **Name the downstream reader of every field you constrain.** From `comic/scene_agent.md`:
   *"What that pass needs from you is a sequence whose shape is legible… A summary that says 'they
   talk' gives it nothing to compose against."* Naming who reads the field, and quoting the exact
   bad output, is what makes a bullet checkable rather than exhortative. Every bullet below that
   asks for something says who reads it.
2. **State the ownership boundary and the reason.** From the same file: *"You are not laying out
   pages… that needs the whole issue in view and you have only this segment."* The reason is the
   load-bearing half. Both agents here need it: chrono is not selecting, and dlgx is not placing.

---

## 1 · The role/overlay split, stated once so eight files do not each re-derive it

**The role prompt is the job. The overlay is what this medium changes about the job.** Duplicating
role content into four files is how they fall out of sync, and it is the specific way the retired
v1 overlays decayed — `8ae1fc2` retired four of them, and the retire commit's own note says the
craft was folded forward into the role prompts, which is what left the remaining files orphaned.

### Never enters any of the eight overlays

These are role-prompt property. An overlay that repeats one of them creates a second copy that will
drift, and the copy will win, because it is closer to the model's answer.

| Belongs to | Owner |
|---|---|
| id canon — `chr_`, `lane_`, `dlgx_chr_NNNN_NNNN`, zero-padding, never-reuse | `chrono_agent.md` "Canon"; `dlgx_agent.md` "Canon" |
| the envelope shape — `roster[]` vs `nodes[]`, `exchange` as an integer, `has_more` semantics | `dlgx_agent.md` "The two shapes you run in" |
| "this is the only call", one-pass-forward, counters only rising | `chrono_agent.md` |
| lane declaration, the shown-vs-referred test, `lane_seq` uniqueness | `chrono_agent.md` |
| the freedom gate table (STRICT/BALANCED/CREATIVE) and the four `pass` verdicts | `dlgx_agent.md` |
| `warrant`, and "if you cannot write the warrant, delete the line" | `dlgx_agent.md` |
| the ambient-line permission and `ambient: true` | `dlgx_agent.md` |
| `dlg_` is never modified; a rewording is a new node carrying `rewords` | `dlgx_agent.md` |
| extent vs evidence | both role prompts |
| the band numbers themselves | `policy.py`, injected at segment 2.5 as RESOLVED RUN POLICY |

The band numbers are the subtle one. `directive_block()` (`storyatom/policy.py:621-713`) already
puts every resolved band, `event_grain_directive`, `dialogue_directive`, `pacing_rule` and
`coverage_rule` into the payload. An overlay must **not** restate a band. It may *reason from* one
— "cuts_agent will select 20–40 shots from what you index" — because the reasoning is the medium
fact and the number is only the citation.

### Always enters the overlay, never the role prompt

- What one unit **is** in this medium (the title line).
- What the agent must **look for** that it would not look for in another medium.
- Who **downstream** consumes this agent's output in this medium, and what shape that consumer needs.
- The **self-check number** for this medium.
- Any **ownership boundary** that only exists in this medium (comic dlgx does not choose lettering;
  trailer chrono does not select).

---

## 2 · The self-check, and why every overlay gets one

`chrono_agent.md` already carries a grain check as a six-step procedure with a `grain_check` field
behind it, and it is the strongest thing in either role prompt: *"do not carry the unit as a
feeling. Carry it as a number, state the number, and read it against the last number you stated."*

That is the pattern. **Every one of the eight overlays closes with one comparison the agent must
state a number for before it closes its answer.** Not a description of the medium — a division it
performs and writes down.

The reason is measured. Both role prompts already contain prose telling the agent not to do the
thing it then did:

- `chrono_agent.md` says *"do not vary the grain"* at length, with the failure named twice. The
  live run drifted in all three scopes anyway (§3.2 below).
- `dlgx_agent.md` says *"Most lines need nothing"* and *"expect to author a small fraction of what
  `dlg_` already holds."* The live run reworded 41% of the source's lines under feature-length and
  authored 260 lines under short-film against a 30-event index.

Prose describing a failure does not prevent it. A number the agent has to write next to a prior
number does — that is the whole finding behind `grain_check`, and it is the thing to replicate.

**Where the self-check lands.** chrono has a field for it already: extend `grain_check` /
`sweep_close`, do not invent a parallel field. dlgx has no numeric field; its self-check goes in the
`rule` string on the roster row, which is already free text the agent is required to justify itself
in. Neither overlay may mint a new field — field addition is a schema change and belongs with
whoever owns `agent_prompts/design/`.

---

## 3 · The evidence these overlays are written against

All figures below were re-measured directly from
`C:/Users/thriv/Downloads/story-atom-runs/interknotted-ep1-201389d835/store.db` for this document.
Source: 1,503 rows. Three scopes ran: comic, feature-length, short-film. **No trailer run exists in
this store** — every trailer figure in this document is either declared in `policy.py`, recovered
from v1, or explicitly marked unmeasured.

### 3.1 · Both agents ran per scope, on a byte-identical role prompt

`chr_` by scope: comic 80, feature-length 56, short-film 30. `dlgx_` by scope: short-film 260,
comic 245, feature-length 174. So the two agents did run three times over the same source, and the
only thing that differed between the three calls was the resolved-policy block at segment 2.5 —
one sentence of `event_grain_directive`, one of `dialogue_directive`. Segment 7 was identical,
because `overlay_path` found nothing.

### 3.2 · Grain drift is present in every scope, not just feature-length

Measured as rows-per-event over the first quarter of the index against the last quarter, using each
bullet's own `extent`:

| Scope | Events | Whole index | First quarter | Last quarter | Slope | Rows unclaimed |
|---|---|---|---|---|---|---|
| comic | 80 | 18.7 | **3.2** | **36.6** | 11.4× | 135 |
| feature-length | 56 | 26.7 | **5.3** | **59.2** | 11.2× | 97 |
| short-film | 30 | 49.8 | **18.4** | **58.1** | 3.2× | 216 |

The brief's 5.3 → 36.9 figure is the same fault measured on a different cut of the feature index;
by quarters it is worse. **The fault is not scope-specific, so the correction cannot live only in
one overlay** — which is exactly why the role prompt keeps the grain check and each overlay only
re-points it at a medium-specific quantity.

### 3.3 · dlgx is running as a blanket reword pass, not as a fill pass

| Scope | Authored `dlgx_` | Carrying `rewords` | Net-new lines | Authored ÷ `chr_` events | Mean words |
|---|---|---|---|---|---|
| short-film | 260 | 252 | **8** | **8.7** | 7.1 |
| comic | 245 | 177 | **68** | 3.1 | 7.5 |
| feature-length | 174 | 170 | **4** | 3.1 | 6.2 |
| (source `dlg_`) | 413 | — | — | — | 6.4 |

Two things fall out, and the second is the one nobody has said yet.

- Under the film scopes, 97–98% of everything dlgx wrote is a rewording. 170 rewordings against 413
  source lines is **41% of the source's dialogue reworded** under feature-length, and 252 is **61%**
  under short-film — against a role prompt that says *"Most lines need nothing."* The over-authoring
  the role prompt warns about ("568 lines against a source holding 413") is real in aggregate but is
  arriving through pass 1, not pass 2.
- **The shortest form authored the most.** Short-film wrote 260 lines over a 30-event index — 8.7
  authored lines per indexed event, against 3.1 for both other scopes. That is exactly backwards for
  the medium, and it is the single most diagnostic number available for the dlgx overlays.

Ambient lines emitted across the whole run: **0**. The permission is live and unused; no overlay
should spend a bullet on it.

### 3.4 · Titles

Feature-length named 19 of its 23 scenes with a line the scene delivers — `'whaaat'`, `'dad'`,
`'scratch ya tomorrow'`, `'six years'` twice. Short-film named all 4 by what the scene does — `'the
offer lands'`, `'the last day begins'`, `'the confession at the falls'`, `'into the void'`. Comic
pages carry `title: None` on all ten.

**This is not chrono's or dlgx's fault and no overlay in this specification fixes it.** It is
recorded here because the recovery found the only sentence in the corpus that addresses it —
v1 `trailer/scene_agent.md`: *"Your `title` should name the movement's job… and the summary should
say what the movement does to the viewer."* That sentence belongs in a `scene_agent` /
`cuts_agent` / `page_agent` overlay, and someone should write it. Naming it here so it is not lost
again.

### 3.5 · The comic panel band forbids the pages the comic pacing rule asks for

`policy.py` comic `pacing_rule`: *"Vary panels per page deliberately: a splash is one, a grid is
nine."* comic `bands["panel"]`: `Band(floor=3, ceiling=7)`. A splash and a nine-grid are both
outside the band. The live run produced panel budgets 6, 6, 5, 6, 6, 5, 4, 5, 5, 4 — inside the
band, uniform, `spread=false` on all ten, no splash and no grid. **The run was compliant.** This is
a `policy.py` contradiction, not an overlay gap, and the comic chrono overlay must not try to fix it
by asking for one-panel or nine-panel moments the band will refuse.

---

# The eight overlays

Each section gives the literal title line, the literal opening sentence, the bullets, the
self-check, and the split.

---

## 4 · chrono × comic

**Path** `agent_prompts/scope/comic/chrono_agent.md`

```
## SCOPE OVERLAY — COMIC: a chrono event is A MOVEMENT READ AT THE GRAIN A PAGE IS CUT FROM

Everything above still holds. What changes is the resolution you read the motion at, and what has
to be visible in it.
```

**AMENDED AFTER THE UNIT SETTLED.** This section originally read *a chrono event is a PANEL-SIZED
MOMENT*, on the strength of a `policy.py` directive that said *"One event is a moment a single
panel could hold."* Both were panel granularity stated as policy, at the wave whose unit is the
motion of the story, and the directive arrived **below** the role prompt in the payload — so on
this scope the agent read the motion unit and then read a line redefining a bullet as a picture.
The directive now sets a resolution and leaves the unit alone, and the one-drawing test moved to
`roles/panel_agent.md`, which is the wave that authors the drawings and the only one that can see
a page while it asks.

What survives here unchanged is everything about **visibility**: the overlay's job is to say what
the resolution excludes, what it costs when the exclusion is done wrong, and who reads the result.

### What the overlay must tell the agent to look for

- **A bullet is still one movement, and this medium requires a body in it.** The test is not
  whether the moment matters, and it is **not** whether the moment resolves to exactly one drawing
  — it is whether you can say who is visible and what they are doing. *cast_lyra sets the cup down
  without answering* has a body in it. *cast_lyra decides not to argue* is the same moment with
  nobody in it, and `panel_agent` at wave 5 will draw a person standing still.
- **A stretch with no visible body is still indexed — as an interval, not as an event.** The role
  prompt's gap marking is the instrument, and it is worth more in this medium than in any other,
  because the comic's ellipsis is the gutter. Say *what the reader supplies across it.* Live
  evidence that this pays: `panel.gutter_jump` was filled on 34 of 47 panels and reads like craft.
- **Name the downstream reader.** `page_agent` composes at wave 4 and `panel_agent` at wave 5, and
  the comic `frame` band is 1–1 — a panel *is* the drawn image. So your index is the raw stock a
  page is cut from, and a moment you did not index is a panel that cannot be drawn.
- **You are not composing pages.** Reuse the ownership sentence recovered from
  `comic/scene_agent.md` and its reason: a single later pass composes every page of the issue at
  once, and that needs the whole issue in view. Do not group bullets toward a page, do not stop
  because a page seems full, and do not thin the index because the issue seems long. `page_agent`
  selected 47 panels from your 80 bullets on the live run, and over-supply is the correct state.
- **Index the quiet stretch by what changes in it — the comic version.** The role prompt's
  loudness-is-not-incident rule bites hardest here, because loud prose is also the most drawable
  prose. A crowd, a dance and a shout all have obvious pictures; an offer across a table has one
  picture and ten changes. The live comic index ran 3.2 rows per event across the party and 36.6 by
  the close. Draw the table.

### Self-check the agent states before closing

> In `sweep_close`, add: **the count of bullets whose `line` names no visible participant.** State
> it as a fraction of the index.

It is a number the agent can compute off its own `participants[]`, it targets the one failure that
is medium-specific (an event nothing can draw), and unlike the grain ratio it cannot be flattered by
writing the rest of the source more coarsely.

The grain ratio stays as the role prompt defines it. Do not restate it here.

### Overlay vs role

| In this overlay | Stays in `chrono_agent.md` |
|---|---|
| the unit is bounded by drawability | the sweep, one pass forward, no restart |
| the un-drawable moment becomes an interval, not a bullet | gap marking as a mechanism |
| `page_agent`/`panel_agent` are the readers; frame band is 1–1 | the `grain_check` procedure and cadence |
| you are not composing pages, and why | `dlg_` claiming, ids-not-names, `sweep_close` |
| the visible-participant count | there is no ceiling |

Do **not** put the balloon budget in this overlay. It is dlgx's and page_agent's, and a chrono
bullet has no balloons.

---

## 5 · chrono × feature-length

**Path** `agent_prompts/scope/feature-length/chrono_agent.md` *(create the directory)*

```
## SCOPE OVERLAY — FEATURE-LENGTH: a chrono event is a NOTCH ON THE SPINE

Everything above still holds. What changes is that the index is measured, not just applied.
```

This is the scope with no medium-specific unit worth redefining — `policy.py` says *"a change that
advances a thread or discloses something"* and that is right. What the feature needs from its
overlay is **evenness**, because it is the only scope whose wave 4 segments a full three-act arc
out of the index (`scene` band 24–70, floor 1.4 scenes per 100 rows) and therefore the only scope
where a grain slope re-weights the acts against each other.

### What the overlay must tell the agent to look for

- **The index is a spine and a spine is indexed evenly, or the acts come out the wrong size.**
  `scene_agent` builds 24–70 scenes from your bullets and cannot read the source. A third of the
  source indexed at a seventh of the resolution becomes a third of the film built from a seventh of
  the material, and nothing downstream can tell.
- **Carry the measured slope as the reason.** Live feature index: 5.3 rows per event over the first
  quarter, 59.2 over the last — an 11.2× slope, 97 rows left inside no extent. Name the number. The
  role prompt's own citation of this failure did not prevent it; the overlay's job is to make the
  agent state its position against it rather than read about it.
- **The pivot test is the feature's test.** The role prompt already has it. What the overlay adds is
  the scope-specific consequence: an offer, a condition, a price and an answer folded into one
  bullet is one selectable moment where `scene_agent` needs four, and the feature band has room for
  all four. In a comic that compression costs panels; here it costs scenes, and scenes are what the
  band counts.
- **Take the check at act joins, not only at row intervals.** The feature is the one scope with a
  declared `act_shape` of five movements (setup → confrontation → escalation → climax →
  resolution). Those are the joins where a slope is worth catching, because a slope that straddles
  an act boundary is the one that changes the film's proportions.

### Self-check the agent states before closing

> In `sweep_close`, state **opening rows-per-event against closing rows-per-event as a ratio**, and
> then state **rows-per-event for each act of the declared act shape.** Five figures, one per
> movement.

Per-act figures are the feature-specific addition. A single opening/closing pair can hide a slope
that reverses; five figures cannot, and they are the figures `scene_agent` would need if it could
ask. A ratio above 2.0 between any two acts is a fault to state in the field, not to smooth.

### Overlay vs role

| In this overlay | Stays in `chrono_agent.md` |
|---|---|
| the index is a spine; evenness is the scope's requirement | the grain check as a six-step procedure |
| the measured 11.2× slope and 97 unclaimed rows | the pivot test itself |
| the act-shape cadence for taking checks | density-follows-incident |
| the five per-act figures | the `grain_check` field and its three values |

Do **not** restate the scene band (24–70). It is in the resolved-policy block already. Reason from
it once, by name, and move on.

---

## 6 · chrono × short-film

**Path** `agent_prompts/scope/short-film/chrono_agent.md`

```
## SCOPE OVERLAY — SHORT-FILM: a chrono event is a MOMENT THE CENTRE COULD TURN OUT TO BE

Everything above still holds. What changes is that the centre does not exist yet.
```

**This overlay exists to correct a wave-order error in `policy.py`.** The short-film
`event_grain_directive` reads *"One event is a change that bears on the centre. Everything else
folds up into the event it serves."* But the centre is declared at **wave 4**, by `scene_agent`,
under the surviving `short-film/scene_agent.md` overlay — *"State the center once. Put it in
`assumptions[0]`."* chrono runs at **wave 3**. It is being asked to filter against a decision that
has not been made, and the only thing it can filter against is its own guess at what the centre will
be.

The measured cost is the worst coverage in the run: 30 events, 49.8 rows per event, **216 rows left
inside no extent** — 14% of the source unavailable to a wave whose job is to pick one potent centre
out of it. `scene_agent` then chose a centre from a shortlist chrono had already narrowed.

### What the overlay must tell the agent to look for

- **You are not choosing the centre. Wave 4 chooses it, from what you indexed, and it never reads
  the source.** Reuse the recovered ownership form and its reason: *that decision needs the whole
  piece in view as a set of candidates, and you have only the source.* This is the single most
  important sentence in the overlay.
- **So read "bears on the centre" as "could bear on a centre".** A change that could plausibly be
  what this short turns out to be about is indexed. The directive is a unit, not a filter, and the
  role prompt is right that it names no count.
- **The candidate a short is built on is usually quiet.** The short-film scene titles the live run
  produced — *the offer lands*, *the confession at the falls* — are all pivots in dialogue-thin
  stretches, and those are exactly the stretches the grain drifts across. Index them at the opening
  unit.
- **Unclaimed rows are this scope's specific failure.** 216 rows fell inside no extent. Name the
  number. The short cuts bridges *at wave 4* — cutting them at wave 3 removes the option rather than
  exercising it, and nothing downstream can tell the difference between a bridge the short chose to
  cut and a bridge nobody indexed.

### Self-check the agent states before closing

> In `sweep_close`, state **rows left unclaimed, as a count and as a percentage of the source**, and
> beside it **the longest single unclaimed run.** Then name, in one clause, what is in that run.

The percentage alone lets a large total hide in many small gaps; the longest run is what catches the
stretch that was skipped. And naming what is in it is the cheapest possible proof that the agent
looked, rather than arriving at a number it could not account for.

### Overlay vs role

| In this overlay | Stays in `chrono_agent.md` |
|---|---|
| the centre is wave 4's, and why chrono cannot filter on it | extent contiguity ("each bullet's extent should begin where the last one ended") |
| "bears on the centre" reads as "could bear on a centre" | `sweep_close`'s existing four figures |
| the 216 unclaimed rows | the loudness-is-not-incident rule |
| the unclaimed-run check | one pass forward |

**Flag for whoever owns `policy.py`:** the short-film `event_grain_directive` asks wave 3 to apply a
wave-4 test. An overlay can contain the damage; it cannot fix the directive. This should be raised
as its own change.

---

## 7 · chrono × trailer

**Path** `agent_prompts/scope/trailer/chrono_agent.md` *(create the directory)*

```
## SCOPE OVERLAY — TRAILER: a chrono event is A SHOT WORTH SHOWING OUT OF CONTEXT

Everything above still holds. What changes is that you index for charge and select nothing.
```

**Unmeasured.** No trailer branch ran in the live store. Everything below is grounded in
`policy.py`'s declared trailer policy and in the four v1 trailer overlays recovered from `985c049`,
and should be marked as such in the file itself.

### What the overlay must tell the agent to look for

- **Charge, and specifically reversal.** The v1 impact test — *"If you cannot say what a beat does
  to the viewer, cut it"* — belongs to the cut, not to the index, but its inverse belongs here:
  index the moment where something turns over. A refusal, a reveal, a door opening on the wrong
  thing, a face changing. Those are what `cuts_agent` has to have and cannot invent.
- **You are indexing, not cutting. Say the boundary and the reason.** `policy.py` already says it —
  *"selection proper happens later, in the cut"* — and the overlay should hold the line hard,
  because a trailer grain feels like a licence to select. `cuts_agent` at wave 4 chooses **20–40
  shots across 4–8 movements**. If your index is 40 bullets, it has no choice to make; it has a
  transcription task. **Over-supply is the deliverable.**
- **Read the whole source at this unit anyway.** This bullet was written against a `policy.py`
  directive reading *"a moment that could not be a shot simply does not form an event here"*, and
  described it as "a filter on the *unit*, not permission to stop sweeping". **That reading did not
  survive contact with the runs.** Seven probe indexes left between 108 and 1,061 rows inside no
  extent and every one reported none unclaimed: an agent handed a sentence saying some moments do
  not form events reads it as permission to leave rows out, because that is what it says. The
  directive was rewritten — charge is now a test on what the **line** names, never on a bullet's
  right to exist — and the sentence is gone. The instruction that survives is the one this bullet
  was always trying to give: the role prompt's *index to the last row* is not relaxed by the
  trailer's selectivity, and the trailer is the scope where an agent will most naturally confuse
  the two.
- **The lane tags are what let the cut break chronology safely.** This is the trailer's one genuinely
  medium-specific structural claim, and it is not in any prompt today. v1 `trailer/scene_agent.md`:
  *"Order matters more than chronology… continuity of *feeling* outranks continuity of plot."*
  `cuts_agent` is allowed to reorder freely — and it can only do that without losing the story if
  your `lane` plus `lane_seq` still records what actually happened when. Under a feature the lane
  discipline is bookkeeping. Under a trailer it is the safety rail on the one wave permitted to
  scramble the order.
- **Do not withhold at index time.** v1's withholding rule — *"Beats may show a consequence without
  its cause"* — is `cuts_agent`'s permission, and an index that pre-withholds hands the cut a hole
  it cannot fill. Index the cause and the consequence; let the cut drop one.

### Self-check the agent states before closing

> In `sweep_close`, state **the index size against 40** — the ceiling of the `cut` band — as a
> ratio. State it whatever it says.

Under 2:1 means you selected instead of indexing, and the correction is the role prompt's: more
bullets from here on. This is the trailer's version of the grain check, and it targets the one
failure the trailer's own directive invites.

### Overlay vs role

| In this overlay | Stays in `chrono_agent.md` |
|---|---|
| index for reversal and charge | the whole sweep discipline, unchanged |
| you index, `cuts_agent` selects 20–40 from 4–8 movements | lane declaration and the shown-vs-referred test |
| the lane tags are the cut's safety rail | `lane_seq` uniqueness |
| do not pre-withhold | "there is no ceiling" |
| the index ÷ 40 ratio | `has_more` is a report |

Do **not** put the trailer's act shape (hook → promise → escalation → button) in this overlay as
something to index toward. It is a segmentation shape, it is already in the resolved-policy block,
and an index organised toward it is an index that has selected.

---

## 8 · dlgx × comic

**Path** `agent_prompts/scope/comic/dlgx_agent.md`

```
## SCOPE OVERLAY — COMIC: an authored line is A BALLOON, AND A BALLOON IS PICTURE THE PAGE DOES NOT GET BACK

Everything above still holds. What changes is that your line costs drawn space.
```

This is the one dlgx overlay with a hard physical constraint behind it, recovered nearly intact from
v1 `comic/beat_agent.md` and already half-folded into `page_agent.md`'s rent metaphor.

### What the overlay must tell the agent to look for

- **Every line you write has to fit on a page that has not been drawn yet.** v1's number, carried:
  *"A page carries roughly 3–5 balloons per panel at most, and far fewer on a splash."* The live run
  ran **1.85 dialogue entries per panel** (87 across 47 panels) and its pages declared 4–10 balloons
  each. So the real working density is under two, and v1's 3–5 is the outside edge, not the target.
- **Overflow is a split, not a squeeze — but the split is not yours.** v1 said *"that is two pages —
  split the beat."* You have no beats and no pages; wave 4 does. What you owe instead is the
  ownership sentence: **an exchange whose authored lines cannot be lettered is not a page problem
  you can solve at wave 3.2, so write fewer lines rather than shorter ones.** Ten thin lines cost
  ten balloons; three lines that carry the exchange cost three.
- **The comic's own voice is the caption, and it is the mode you will underuse.** Your `mode` set is
  `spoken` · `narration` · `interior`, and in this medium `narration` letters as a caption and
  `interior` as a thought balloon. The live comic run used `caption` on **1 of 87** panel dialogue
  entries and `thought` on none. A caption is the one instrument that carries time, place and
  interiority without a body in the panel — and it is the correct answer for a stretch where the
  chrono bullet has no visible participant.
- **A caption is not a place to park prose.** Say this in the same breath, because the permission
  above is exactly the on-the-nose failure's favourite route. A caption still needs a `warrant`, it
  still may not introduce anything the registries do not hold, and *"the prose said she was
  worried"* becomes a caption no more legitimately than it becomes a line.
- **You do not choose the lettering style.** `panel_agent` at wave 5 writes `lettering` on each line
  it places, and the reason is the ownership reason: **a tail has to land on a body, and the body is
  in the panel, which does not exist yet.** State the boundary; do not emit a style.

### Self-check the agent states before closing

> In the roster row's `rule`, state **authored lines in this exchange ÷ `chr_` events in it.**

The comic `frame` band is 1–1, so an event is a panel, and this ratio is *balloons per panel* one
wave early. The live run's own pages sit at 1.85. **Above 3 and the exchange cannot be lettered at
any believable balloon density** — v1's own ceiling, arrived at from the other end.

Comic is also the one scope where net-new authoring was substantial in the live run (68 lines
against 4 and 8 for the film scopes), so this ratio is the one that will actually fire.

### Overlay vs role

| In this overlay | Stays in `dlgx_agent.md` |
|---|---|
| a line costs drawn space; the density numbers | the freedom gate and the four `pass` verdicts |
| the caption/thought mapping of `mode` | the necessity test |
| the caption is not a place to park prose | `warrant`, and "if you cannot write the warrant, delete the line" |
| lettering is `panel_agent`'s, and why | the on-the-nose and voice-collapse failures |
| lines-per-event ratio | ambient lines, `rewords`, the id form |

Do **not** enumerate `balloon | caption | thought | whisper | burst | off_panel` here. That
enumeration is `panel_agent`'s field and it is currently missing from `panel_agent.md` — the only
copy left is in the unreachable `agent_prompts/scope/comic.md`. Fixing that is a `panel_agent`
change, and putting the list in a dlgx overlay would create the second copy that drifts.

---

## 9 · dlgx × feature-length

**Path** `agent_prompts/scope/feature-length/dlgx_agent.md` *(create the directory)*

```
## SCOPE OVERLAY — FEATURE-LENGTH: an authored line is CONNECTIVE TISSUE

Everything above still holds. What changes is which pass has work.
```

The feature is the only scope with room for an exchange to play at length — `beat` band 5–14, `evt`
2–5, 24–70 scenes. That room is what makes pass 2 meaningful here and it is exactly the pass that
did not run.

### What the overlay must tell the agent to look for

- **The turn the source walked past.** A refusal, a bargain, an order, a name said aloud — the role
  prompt's list — and in a feature these are the moments that get a whole scene rather than a shot.
  `scene_agent` will build a scene around one; if the words are missing the scene plays as
  narration with people standing in it.
- **The measured fault is the reword pass running as a blanket.** Live feature-length: **174
  authored lines, 170 of them rewordings, 4 net-new.** Those 170 rewordings are **41% of the
  source's 413 lines** — against a role prompt that says most lines need nothing. Name the numbers.
  A rewording is not free: it creates a second line the whole downstream has to choose between, and
  a run that rewords two lines in five has decided the source cannot be performed.
- **Say what a reword is for, since the overlay is where the medium decides.** In a feature the
  answer is `delivery` — the speaker's declared `delivery` quality against the shape of the sentence.
  A line that already survives its speaker's delivery is a line you leave alone. That is the whole
  trigger, and *"it could be sharper"* is not one.
- **Connective, not additive.** The feature's authored line closes a gap between two things the
  index already holds. If the line makes a third thing true, it is the role prompt's
  line-that-adds-an-event and it is wrong here for the ordinary reason.

### Self-check the agent states before closing

> In the roster row's `rule`, state two numbers: **rewordings ÷ `dlg_` lines in this stretch**, and
> **net-new lines in this exchange.**

Two numbers because the two passes fail in opposite directions and one figure cannot see both.
Above 0.25 on the first and you are rewriting a script that was already written. A `fill` verdict
with 0 on the second is a roster row whose verdict and output disagree — which is precisely the
shape the live run produced 56 times over.

### Overlay vs role

| In this overlay | Stays in `dlgx_agent.md` |
|---|---|
| the feature's room, and why pass 2 matters here | the three passes and their order |
| the 170-of-174 / 41% measurement | the ladder and the `rule` field's existence |
| a reword is triggered by `delivery`, not by taste | write-to-the-corpus, voice collapse |
| connective-not-additive | `rewords`, and `dlg_` immutability |
| the two ratios | the exchange as a fan-out unit |

---

## 10 · dlgx × short-film

**Path** `agent_prompts/scope/short-film/dlgx_agent.md`

```
## SCOPE OVERLAY — SHORT-FILM: an authored line is A LINE THE SHORT CANNOT CUT

Everything above still holds. What changes is that silence is the default here, not the exception.
```

**This overlay has the sharpest number in the whole specification behind it.** Short-film authored
**260 lines over a 30-event index — 8.7 authored lines per indexed event**, against 3.1 for both
other scopes, in the medium whose entire declared discipline is *"prefer fewer containers, more
inside them"* and *"cut the bridge and trust the audience across the gap."* The shortest form talked
the most, by a factor of nearly three.

### What the overlay must tell the agent to look for

- **The short's method is subtraction, and you are the one wave that only adds.** Every other
  short-film instruction in the system compresses: the scene band is 6–18, the segmentation
  directive cuts bridges, the surviving `short-film/scene_agent.md` overlay tests every scene
  against the centre. Nothing tells dlgx to compress, and the run shows what happens.
- **A line survives here only if the piece loses something when you delete it.** This is the role
  prompt's necessity test with the burden reversed for the medium: not *does the story turn on
  something said here*, but *delete this line — does the short still turn?* The short's turn is one
  moment, not a sequence of them.
- **The four movements are the whole budget.** `act_shape` for this scope is *centre established →
  pressure → turn → residue*. There are four places a spoken line can be load-bearing in a short,
  and the residue is usually not one of them — v1: *"the exit of the last scene is the whole piece's
  payoff — do not spend it on tidy resolution."* A line at the end that explains the turn is the
  characteristic short-film failure and it reads as craft.
- **Silence is the finished state.** The role prompt already says it. In this scope alone it should
  be stated as the *expected* verdict: `none` on most exchanges, and a roster where most rows are
  not `none` is the run that produced 260 lines.

### Self-check the agent states before closing

> In the roster row's `rule`, state **authored lines in this exchange ÷ `chr_` events in it**, and
> name the live baseline it is measured against: **8.7, which is the number this overlay exists to
> bring down.**

The comparison is the point. A bare ratio is a number the agent has no opinion about; a ratio quoted
against a figure the same agent produced on the same source last time is a comparison it has to take
a position on. This is the same move `grain_check` makes — read the number you just wrote against
the last number that was written.

### Overlay vs role

| In this overlay | Stays in `dlgx_agent.md` |
|---|---|
| the short subtracts and you only add | the necessity test as originally phrased |
| the delete-test with the burden reversed | `none` is the ordinary verdict |
| the four movements as the budget; do not spend the residue | the freedom gate |
| the 8.7 baseline and the ratio | everything about `warrant`, ids and the envelope |

---

## 11 · dlgx × trailer

**Path** `agent_prompts/scope/trailer/dlgx_agent.md` *(create the directory)*

```
## SCOPE OVERLAY — TRAILER: an authored line is A STINGER

Everything above still holds. What changes is that a line here is heard with nothing around it.
```

**Unmeasured** — no trailer run in the store. Grounded in `policy.py`'s trailer
`dialogue_directive` and in v1's two trailer overlays, both recovered verbatim.

### What the overlay must tell the agent to look for

- **The context-free test, which is the trailer's whole discipline in one sentence.** A stinger is
  heard by somebody who has not seen the film. **If the line needs the scene around it to land, it
  is not a stinger** — it is a line from the film, and it will play in the cut as a fragment of a
  conversation nobody is having. This is the operative test and everything else follows from it.
- **The v1 numbers, carried and attributed.** `trailer/beat_agent.md`: *"Dialogue is a stinger, not
  a conversation. One line per beat, at most, unless the exchange itself is the hook."*
  `trailer/scene_agent.md`: *"pull the two or three lines that land, and let the rest of the
  movement play without speech."* `policy.py` agrees and goes further: *"Most shots carry no spoken
  line at all."* Against a `cut` band of 20–40 shots, the whole trailer's spoken content is a
  handful of lines.
- **Do not resolve.** v1: *"Select images and lines that raise better questions. A scene that
  answers the central question does not belong in this cut."* Applied to an authored line this is
  concrete: a line that explains the premise is the one the trailer must not have, and it is the
  easiest line to write.
- **Reach for the source's own lines first.** This is where the trailer inverts every other scope.
  Elsewhere pass 1 is a delivery fix. Here, the extract is a menu, and the strongest thing you can
  do for a cut is leave a good `dlg_` alone so `cuts_agent` can use it whole. A trailer's most
  quotable line is almost always one the source already wrote.
- **There are no beats and no scenes.** `wave5_agent=None` for this scope; wave 4 is `cuts_agent`
  and the branch goes straight to frames. Your exchanges are runs of `chr_` and nothing else. Say
  so, because the role prompt's talk of containers at wave 4 reads differently here.

### Self-check the agent states before closing

> In the roster row's `rule`, state **the number of lines this exchange contributes to a cut of 20–40
> shots**, and **how many of the source's own `dlg_` in this stretch you left untouched.**

The second figure is the trailer-specific one and it is the only self-check in this specification
that rewards inaction. Everywhere else the agent counts what it wrote; here it also counts what it
declined to touch, because leaving a strong source line intact is the highest-value move available
to this wave in this medium.

### Overlay vs role

| In this overlay | Stays in `dlgx_agent.md` |
|---|---|
| the context-free test | the freedom gate and the passes |
| one line per shot at most; most shots silent | `rewords` and `dlg_` immutability |
| do not resolve | `warrant` |
| reach for the source's own lines first | the id form and the envelope |
| no beats, no scenes, wave 4 is `cuts_agent` | the ambient permission |
| the two counts | voice collapse |

---

## 12 · Open items this specification does not close

- **`full-feature` gets no overlay here.** It is a fifth key in `SCOPES` and it resolves to
  `agent_prompts/scope/full-feature/`, which does not exist. The assignment named four scopes. Under
  `full-feature` the grain directive is finer than feature-length's — it now reads *every distinct
  movement the source contains is indexed in its own right, and nothing folds into a neighbour for
  being small or quiet*, having previously read *"if two things could be shown in different shots,
  they are two events"* — and the scene band is 16–120, so the feature-length chrono overlay is
  close to right for it but the numbers are not. Decide deliberately; do not let it inherit by
  accident.
- **Five orphaned scope files.** `agent_prompts/scope/{comic,feature-length,full-feature,
  short-film,trailer}.md` are read by nothing — `roles.py:206` is the only reader of anything under
  `scope/`, and it only resolves `<scope>/<agent>.md`. `comic.md` holds the only surviving copy of
  the six-token lettering vocabulary and the tail-lands-on-a-body rule. Either wire them or move
  their contents into files that are read.
- **`comic/scene_agent.md` is orphaned too.** Comic's wave-4 agent is `page_agent`, so
  `scope/comic/scene_agent.md` — the newest and best overlay ever written in this system — is never
  loaded. Its ownership-boundary sentence is reused three times in this specification. The file
  itself should either be renamed to `page_agent.md` with its content adapted, or deleted so it
  stops looking live.
- **The title rule has no home.** §3.4. It is `scene_agent`/`cuts_agent`/`page_agent` work.
- **Two `policy.py` faults are named here and fixed by nothing here.** The short-film grain directive
  asks wave 3 to apply a wave-4 test (§6); the comic pacing rule asks for panel counts the comic
  panel band forbids (§3.5).
