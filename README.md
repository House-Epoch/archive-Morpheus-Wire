# Story Atom (greenfield)

Local **agent sandbox** that atomizes multi-format story sources into a coalescent story graph and a deterministic wiki PDF.

Built from the northstar mind map (`Story Atom.mmap` / `Story Atom.md`) in this workspace — no external StoryAtom codebases.

Plan model aliases: **grok-latest** (world / story / entity enrich / scenes / cut / beats / pages
via `XAI_MODEL`, default `grok-4.3`) and **deepseek v4 flash** (frames via `DEEPSEEK_MODEL`).

## Reference images are graph nodes

An image is a source, not a prompt attachment. Attaching the file to every call that might care
about it is wrong twice over: it costs an image payload per call whether or not that call has
anything to do with the picture, and it only works on a provider that can see images at all —
`deepseek-v4-flash` rejects image parts outright (`HTTP 400: unknown variant image_url`), and frames
is the phase that writes what a shot looks like.

So the picture is read **once**, by world and story, the phases that turn source into graph. They
say what it shows and which node it depicts, and the result is a node like any other:

```json
{"id": "ref_001", "asset": "mei.png", "depicts": ["cast_mei"], "kind": "cast",
 "description": "form-fitting red satin qipao with white crane embroidery, high collar, …"}
```

`storyatom/graph/references.py` then resolves it per entity, so every later phase receives the
reference the same way it receives atmosphere or staging — as text, on any provider, and only where
it bears. A cast reference never reaches a prop call. `kind: style` is the one broadcast form, for
an image that sets the look of the piece without picturing any single node, and it is only ever a
deliberate declaration: a reference that names nothing is `unassigned` and reaches nobody, because
letting it drift into `style` would push one character's dress into every shot in the piece.

Measured on one source with one reference photo:

| | states | image tokens | cost | frames naming the garment |
|---|---|---|---|---|
| enrich on DeepSeek, no vision anywhere | 16 | 7,134 | $0.150 | 0 |
| enrich on grok, image attached to every enrich call | 8 | 49,938 | $0.286 | 0 |
| enrich on grok, image attached to cast calls only | 12 | 21,402 | $0.254 | 0 |
| **reference nodes, image read only by world and story** | 10 | **4,756** | **$0.208** | **9 / 17** |

The last row is the point. Frames runs on DeepSeek and cannot see a picture under any arrangement,
yet its shot descriptions now carry the observed garment — because it is reading the graph, not the
image. Broadcasting the file instead cost ten times the image tokens *and* collapsed the appearance
states, because a model handed a photograph tends to return the one state in the photograph.

**A reference is one state, not the whole character.** It fixes what is constant — build, face, hair,
and the culture and register the wardrobe belongs to — and the single state it shows. Every other
state the story implies is still required, dressed consistently with it rather than copied from it.

### Reading it once means proving it was read

Everything above rests on one call actually looking at the picture. If it doesn't, nothing
downstream can tell: every later phase is reading text that simply does not mention the image, and
that reads exactly like a run where no image was supplied. So intake makes the claim checkable.

**Each attachment is announced by name.** `asset_001 (mei.png)` is stated in the message directly in
front of the pixels it belongs to, and the whole roster is listed in the call directive. Unlabelled
attachments are fine with one picture and useless with three — the agent is asked which image each
reference describes, and with nothing to answer by, `asset` is a guess.

**`asset` is checked against what was supplied.** Either spelling resolves — the minted `asset_001`
or the uploaded `mei.png`, since the source grid shows the agent both — and is stored in one
canonical form. A name matching neither is kept, because the observation may still be true, and
reported as `reference_unknown_asset`.

**An image nobody described is reported.** `reference_unread_asset`, logged by the world phase while
the graph can still be re-run. When every reference names its asset the named set is taken as
complete; when some name nothing, the only evidence left is arithmetic — fewer references than
images means at least one was passed over — and a run that describes as many pictures as it was
given is not accused of anything.

**Only world and story receive pixels.** Pages composes panels and so has every reason to want the
picture, and used to be handed it — a second image payload for observations it already receives as
resolved reference text a few lines earlier in the same prompt, with no directive saying what to do
with the file. Scenes and cut took an `images` argument and never sent it.

**The payload is capped in bytes, not just files.** Eight images was the only limit, and it counts
files: eight phone photographs are tens of megabytes of base64 sent to world and again to story,
inside a 25 MB upload allowance that may be entirely pictures. `MAX_IMAGE_BYTES` (16 MB) binds
first, and anything either cap drops is named in the log — an image silently left out of a run looks
exactly like one the agent ignored.

### Why frames is the only DeepSeek phase

Every phase that reasons about what something *looks like* now reads reference nodes rather than
pixels, so vision is not what decides the split. Frames stays on DeepSeek because it is one call per
event and by far the largest generation in the pipeline — every call writes a full previz paragraph,
so it is the one place output throughput and price dominate.

Entity enrich moved to grok-4.3 because it authors wardrobe, physiology and every appearance state.
Live proof of what it was getting wrong: on a Chinese setting with a photograph of a red
crane-embroidered qipao, it returned a *kimono* with tabi socks, geta and hakama, embroidered with
peonies — internally consistent, faithful to the prose's one loose use of "kimono", and contradicted
by the picture. It now returns the qipao, and still returns a blue kimono for the state where the
prose itself says kimono, which is the correct resolution of the two inputs.

## Outputs (service contract)

Every successful project sandbox contains:

| Artifact | Path |
|----------|------|
| Full graph | `sandboxes/<id>/graph/project_graph.json` |
| Story atom (plan alias) | `sandboxes/<id>/graph/story_atom.json` |
| Wiki PDF | `sandboxes/<id>/wiki/project_wiki.pdf` |
| Wiki model | `sandboxes/<id>/wiki/wiki_model.json` |
| Schemas | `schemas/*.schema.json` |

Packaging (graph coalesce + PDF) is **script-only** — no LLM.

## Local project view

The optional local service (`python -m storyatom serve`) exposes project intake, a
scene/beat/frame timeline, story cells, pipeline status, and the wiki PDF.

## Pipeline

1. **World** (xAI Grok) — entities + `world.atmosphere` baseline + `cultures[]` dress idiom
2. **Story** (xAI Grok)
3. **Entity enrich** cast/location/prop (xAI Grok, parallel — needs vision for reference images)
4. **Scenes** (xAI Grok)
5. **Beats** per scene (xAI Grok, parallel)
6. **Frames** per event (DeepSeek, parallel)
7. **Package** → `project_graph.json` + `project_wiki.pdf`

Comic replaces steps 5–6 with a single **Pages** call; trailer replaces steps 4–5 with a **Cut**.

The list above is the **full-feature** pipeline. A scope may run a different one — see
"Per-scope pipelines" below.

## Per-scope pipelines

`scenes → beats → frames` is a *story-decomposition* shape: scenes segment the source in order,
beats decompose scenes in order, frames render events in order. That cascade manufactures
chronology. For a film that is correct. For a trailer it is fatal, because a trailer is a selection
and **reordering** of images, not a decomposition of a story — and no amount of prompt text undoes
a shape the pipeline imposes. So the shape itself is per-scope, declared as `ScopePolicy.phase_plan`:

| Scope | Pipeline |
|-------|----------|
| full-feature / feature-length / short-film | world → story → enrich → **scenes → beats** → frames → package |
| trailer | world → story → enrich → **cut** → frames → package |
| comic | world → story → enrich → scenes → **pages** → package |

Both replace the cascade, for different reasons. A trailer breaks the chronology the cascade
manufactures. A comic is chronological and keeps the scene phase, but its *page* is composed as a
whole — so the per-panel half of the cascade goes, and a single pass authors the issue instead.

The `cut` phase (`agent_prompts/cut_agent.md`) sees the whole graph at once and chooses shots from
anywhere in it, in any order. `storyatom/graph/cut.py` then projects the cut onto the scene/beat
contract the rest of the pipeline reads — a movement becomes a scene, a montage run becomes a beat
— so frames still inherit location, sub-location, dialogue, time of day, atmosphere and cast
staging exactly as before. Nothing downstream knows the difference.

A montage run breaks at a **change of tempo**. A beat carries one `tension.pace`, and a trailer's
escalation is usually authored as one long montage that speeds up inside itself; collapsing it into
a single beat would keep only the first term and delete the acceleration from the graph. An
accelerating montage is a series of runs, each faster than the last.

### Measuring a cut

Cut-mode containers are *synthesised*, so cascade measures misread them: a movement became a scene
because the act shape has that many movements, and a beat holds five events because a montage
grouped five shots. `ScopePolicy.container_mode` switches `scope_adherence` onto what the agent
actually chose — **movements** against the act shape and **shots** against a shot band.

The harder problem is that a plain chronological retelling passes every other check. The act shape
is there, the pace accelerates, a montage exists — and it is still a synopsis with trailer
vocabulary on it. So every shot names the key event it was drawn from in `source_event_id`, and
`graph/cut.py` measures the cut order against story order:

| Field | Meaning |
|-------|---------|
| `forward_ratio` | share of consecutive shots that move forward through the story; 1.0 never looked back |
| `hook_position` | where in the story the opening image came from, 0..1 |
| `backward_jumps` | how many times the cut reached back |

`forward_ratio ≥ 0.9` raises `cut_follows_chronology` and reads as scope drift; a hook drawn from
the story's own opening raises `cut_hook_from_opening`. The judge reports both as
`reorders_not_recounts` and `hook_not_from_opening` — real content checks rather than proxies.

### Comic — the page is authored whole

A comic page is composed as a unit: panel count, panel size and the page turn are one decision.
None of them is decidable one panel at a time, and the old pipeline decided them exactly that way —
the beat phase chose how many panels a page had, the frame phase chose each panel's shape in its own
call, in parallel, blind to the others.

The result was not uneven, it was **undrawable**. In a live issue, 22 of 45 pages claimed a full-page
panel alongside other panels; one page claimed three splashes across three panels. A splash *is* the
page.

So one call lays out the whole issue and `storyatom/graph/pages.py` projects it — one beat per page,
one event per panel, one frame per panel. A page authors at **concept** level rather than previz,
which is what lets an issue fit in one response and why no frame pass follows: the panel's own visual
is the shot.

**Geometry is a template, not free-form sizes.** "Sizes that add up to about one page" is an
arithmetic constraint, and it did not hold — three live runs returned pages summing to 1.33, 1.50 and
2.00 of a page, the last with the fractions written into the prompt. A page now picks one of ten
tilings and supplies exactly that many panels:

| `layout` | panels | pages | the page |
|----------|--------|-------|----------|
| `spread` | 1 | **2** | one image across two facing pages — the apex. Opens on a verso |
| `splash` | 1 | 1 | the whole page — the reveal, the arrival |
| `two_stack` | 2 | 1 | a moment and its consequence |
| `three_tier` | 3 | 1 | establish, act, react |
| `feature_pair` | 3 | 1 | a half above two quarters |
| `four_grid` | 4 | 1 | the working rhythm |
| `feature_row` | 4 | 1 | a half above three sixths |
| `five_beat` | 5 | 1 | pressure building under one image |
| `six_grid` | 6 | 1 | rapid exchange, time passing |
| `seven_beat` | 7 | 1 | the densest page in the book |

Seven panels is the ceiling — past that a page reads as a contact sheet. **Fewer panels means more
importance:** at an apex the count *drops*, six to three to one, so the page gets larger and quieter
as the moment gets bigger.

Area comes from the template, so a page cannot claim room it does not have. The failure became
*inexpressible* rather than discouraged, and the next run returned zero geometry remarks.

Pagination is a plan, not a measurement. Page numbers are authored, so the call knows while composing
whether its turn lands on a recto (seen beside its own setup — nothing withheld) or a verso (invisible
until the reader commits). That is the difference between designing a turn and auditing one.

**The page declares its cast, and panels draw from that roster.** Presence had no declaration layer
in a comic: only each panel said who was in it, so five panels of one page could disagree about who
was in the room and what they were wearing — the same failure as free-form geometry, displaced from
size to cast. Worse, the synthesised beat carried `placements: []` and no `state_changes`, so
`_declared_state_change` returned `""` for *every* beat in an issue. The comic was the one format
with no way to say a change was intended, and every state flip between panels was an undeclared
break by construction.

A page now declares `cast` — who appears anywhere on it, in what state — drawn from the ids the
sequence already lists as present, and it declares a change with the panel it lands on:

```json
"cast": [{"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_dry"}],
"state_changes": [{"cast_id": "cast_1", "from_state_id": "state_dry",
                   "to_state_id": "state_soaked", "during_panel": 3,
                   "reason": "she comes in out of the rain"}]
```

`during_panel` is a 1-based index into the page's own panels — the author cannot name an `evt_*`
because the ids are minted during projection — and `pages.py` resolves it to the `during_event_id`
the continuity checker already reads. Panels before it show `from_state_id`, panels from it on show
`to_state_id`. This is the same discipline as the rest of the graph: a scene declares
`entities.cast_age_state` before its beats, a beat declares `staging` before its frames.

A declared `"cast": []` means nobody and is left meaning nobody — a landscape splash is not a page
whose roster went missing. An issue authored before the roster existed still projects, recovered
from its panels, and says so with `cast_roster_missing`.

**A panel's cast is who is visibly in it, binding both ways** — drawn means listed with state, not
drawn means not listed. Not "in the room", not "just outside the frame". A comic has no off-camera,
so anchoring the rule to visibility rather than presence is what keeps the roster from becoming a
checklist: everybody listed, so everybody drawn, in every panel.

That matters because **who is in frame is the axis that goes flat first**, and it is invisible to
every geometry check. A page can vary its tiling perfectly and still be the same two faces at five
different sizes. Measured across three live issues:

| | panels | distinct framings | longest identical run | panels with nobody in frame |
|---|---|---|---|---|
| orchids6 | 62 | 13 | 4 | 5 |
| orchids7 | 62 | 11 | 6 | 5 |
| orchids9 | 53 | 10 | 5 | **0** |

The last column is the finding. `orchids9` drew fifty-three panels and never once cut away to an
object or a detail — no hand on the rail, no open logbook, no empty chair. Those panels are not gaps
where a character should have been; they are how a comic carries dread and consequence, and they are
what makes the panel that *does* hold a face land. Blessing `"cast": []` as a first-class answer is
therefore the same move as requiring declaration, not a concession to it.

`panel_framing_flat` reports four or more consecutive panels holding exactly the same people, read
straight across pages because the reader does not see page boundaries either. Three is left alone —
a two-shot, a reverse and a return is coverage, not a stuck camera. Runs of empty framings are never
grouped, since a sequence of objects is a device. On the three issues above the check fires once,
once and twice: enough to be worth reading, not enough to be noise.

| Flag | Meaning |
|------|---------|
| `page_template_unknown` / `page_panel_count_mismatch` | the page does not tile — an error |
| `page_sequence_replayed` | pages returned to a sequence already told; dropped, and the issue renumbered |
| `sequence_undrawn` | a sequence the scene phase authored that no page draws |
| `page_rhythm_flat` | 3+ consecutive pages on the same panel count |
| `cast_undeclared_on_page` | a panel draws somebody the page never declared — an error |
| `cast_state_undeclared_on_page` | a panel dresses a declared character differently, with no `state_changes` entry |
| `cast_absent_from_sequence` | the page roster names cast the sequence does not list as present |
| `cast_declared_but_unseen` | a roster name no panel draws — the checklist creeping back in |
| `cast_roster_missing` | the page declares no `cast` at all; the roster was recovered from its panels |
| `panel_framing_flat` | 4+ consecutive panels holding exactly the same people |
| `panel_view_unset` / `panel_view_unknown` | a panel placed in a space that does not say which way it looks |

**A panel points at the geography, or cannot reach it.** A film frame resolves
`camera_facing_direction` → the sub_location's matching `*_view` during the frames phase. A comic
runs no frames phase, and its synthesised frames carried neither a sub_location nor a view: across
three live issues, `camera_facing_direction` was present on **0 of 62, 0 of 62 and 0 of 53** frames.
The page phase is handed the six directional views in its own context — `SUB_LOCATION GEOGRAPHY`,
"place panels against fixtures these views describe" — and had nowhere to point back with, so the
geography reached the prompt and never reached the graph.

A panel now carries `view`, one of the six directions, naming the way it looks; the projection
resolves it against the page's main location and stamps the same `camera_facing_direction` edge a
film frame gets. Same room, two pictures: looking `north` in a shop puts the open front and the road
beyond it in shot, looking `south` puts the mahogany back wall there — a difference knowable only
from the geography, never from the character. A panel in no particular space needs no view, because
forcing a direction on a close-up of a hand would invent geography rather than point at it.

**A page floor the source cannot fill is a floor that gets padded.** `page_band()` was the only band
here that never consulted source size: a 52-line pitch was held to an 18-page floor, told a complete
story in 13 pages, and reached 18 by replaying five pages of its own middle. That was the band
fighting the source, and padding was the compliant answer rather than a lapse. The floor is now
clamped by the story's own size — roughly a page and a half per sequence — while the ceiling stays
the format's. A replayed sequence is still dropped if one appears, and the issue then runs short,
which reads as an honest page count rather than a padded one.

## Run policy — freedom and scope drive the pipeline

`creative_freedom` and `scope` are resolved into a `RunPolicy` (`storyatom/policy.py`) that
changes pipeline behaviour, not just prompt text:

| Knob | What it drives |
|------|----------------|
| `creative_freedom` | density multiplier, invention permissions, source authority, how wide a source window each excerpt resolves — and the directive text every agent reads |
| `scope` | act shape, coverage mode, scene / beat / event **floors and ceilings**, continuation pass counts, per-scope role-prompt overlays |

The resolved band is injected into every system prompt as a `RESOLVED RUN POLICY` block, so an
agent sees the numbers it is held to. Source size can raise a floor but never a ceiling — a trailer
cut from a long novel is still a trailer.

**Ceilings are held by prompting and pipeline shape, never by deleting output.** The continuation
loops stop asking once the ceiling is reached, and the band is stated as a binding contract the
agent counts against before closing its JSON. Nothing truncates a returned list: overage is
recorded as `beats_over_ceiling` / `events_over_ceiling` remarks and surfaces as scope drift, so a
run that overshoots is visible rather than silently cut.

**Freedom does not change sampling.** Every call runs at the same fixed temperature. Freedom is an
instruction and these agents follow instructions; turning it into randomness would blur the
directive rather than sharpen it.

Scope is structural, not a token budget. The old `<100k tokens`-style guidance is gone; nothing
measured it and no agent could act on it mid-scene.

### Scope-specific prompt sets

A scope may re-brief any agent for its medium via `agent_prompts/scope/<scope>/<role>.md`, appended
to the base role prompt. Shipped overlays:

- `comic/` — beat = page, event = panel, page-turn discipline, lettering and SFX
- `trailer/` — scene = movement of the cut, beat = cut, withholding over coverage
- `short-film/` — name the center, test every scene against it

The per-call directives the pipeline appends are scope-aware too, via
`ScopePolicy.segmentation_directive` and `.dialogue_directive`. This matters: a blanket "prefer
over-segmentation, set `has_more` until the source is covered" is correct for a full feature and
directly contradicts a trailer, which selects rather than covers. Likewise "block every spoken
line" is right for a feature and wrong for a trailer, where a line is a stinger. For trailer scope,
`has_more` means *another movement of the cut is needed*, not that source material remains.

### Adherence

`package` measures the finished graph against the band and writes `meta.scope_adherence` +
`meta.continuity` into the graph, `status.json` (shown in the local UI), and `REPORT.md`.

## Atmosphere

Atmosphere is a first-class channel that cascades down the DAG (`agent_prompts/atmosphere_contract.md`):

```
world.atmosphere    genre, tone, register, palette, light_signature,
                    sound_signature, weather_baseline, season, sensory_motifs
  scene.atmosphere  mood, weather, light, palette, sound, tone
    beat.atmosphere light_state, weather, sound, mood_shift  (+ time_of_day)
      frame.atmosphere  RESOLVED BY THE PIPELINE — narrower layer wins,
                        with `inherited_from` recording which layer supplied each channel
```

Frames never author atmosphere, exactly as they never author cast blocking — that is what makes
consecutive shots agree. Location descriptions and directional views stay a **neutral base state**;
atmosphere overlays the set at frame time rather than being baked into it.

## Pacing

Density says *how much*; pacing says *how it moves*, and the two are independent — a run can sit
inside every band and still be a flat line. `storyatom/graph/pacing.py` maps `beat.tension.pace`
onto an ordered slow→fast scale so rhythm is comparable beat to beat, then measures variance and
trend and judges them against the scope's form.

Each scope declares a `pacing_shape`: accelerating for a trailer, contrast for a short film, page
rhythm for a comic, a wave for the features.

**Rhythm is a whole-piece property, but beats are generated one scene per call, in parallel.** A
call that only sees its own scene will run a self-contained arc, and if every scene does that the
piece comes out flat no matter what the prompt says. `RunPolicy.position_brief(index, total)` maps
each scene onto its movement of the act shape and states the pace and event density for that
movement *relative to the rest of the piece* — a trailer's hook holds one image, its escalation
compresses into montage runs, its button stops dead.

```bash
python scripts/judge_scope_fitness.py sandboxes/<project>
```

Scope adherence asks "is this the right size?". The judge asks "is this the right *kind of thing*?"
— tone clarity, acceleration, montage, withholding and residue for a trailer; a declared center,
concentration and contrast for a short. Checks that can only approximate the real property are
marked `proxy` and reported as evidence rather than verdict.

## Culture and dress

Most of what a viewer sees is somebody wearing something, and until now the graph had nowhere to
say what. The world phase could write an era, an atmosphere and a faction uniform; everything else
a person had on was decided per character at enrich time out of era prose, so three people from one
village came back in three unrelated idioms and a garment named in the source turned into the
nearest lookalike from a neighbouring culture.

`cultures[]` is a first-class entity list beside `factions` (`agent_prompts/culture_contract.md`,
`storyatom/graph/culture.py`). The distinction is the useful part:

| Channel | Answers | Example |
|---------|---------|---------|
| `culture` | what world you are **from** | waxed canvas, knotwork at cuff and hem, deck boots turned down |
| `faction` | what body you are **in** | navy patrol cap, badge, duty boots — a mandate, issued |
| `atmosphere` | how the piece is **shot** | sodium light, wet slate palette, late autumn |

They stack: a guard wears the mandate cut by their own culture's hands, so `faction_attire` says
the uniform is on today and `wardrobe.culture_id` says whose idiom it is made in.

```
world.cultures[]        description, aesthetic{silhouette, palette, materials, motifs,
                        ornament, craft, grooming, architecture},
                        dress{everyday|labor|formal|ceremonial → the four wardrobe slots},
                        codes[{marker, meaning}], customs[], taboos[]
  cast.culture_ids[]    which of them this character is of
    wardrobe.culture_id + culture_register   the idiom THIS state is dressed in
```

`dress` uses the same four slots the cast agent fills (`headware`/`top`/`bottoms`/`footware`), so a
register reads into a state without translation. A register is a **rule, not an outfit** — "undyed
linen, wrapped and pinned at the left shoulder, hem to mid-calf" — and phase 3 cuts the specific
garment for a specific moment out of it. Membership is edged either way round (`cast.culture_ids`
or `cultures[].members`), and a world declaring a single culture needs no edges at all: everyone
inherits it.

The block reaches the calls that need it — cast enrich, where wardrobe is actually written, and
location/prop enrich in a variant that carries materials, craft and architecture and none of the
dress instruction. Culture is lasting, so it belongs in a location's neutral base state exactly as
the architecture does; weather and light still do not.

| Flag | Meaning |
|------|---------|
| `culture_without_dress` | values and history, no dress — worldbuilding no frame will show |
| `culture_unworn` | no cast member belongs to it, so the piece never shows it |
| `cast_without_culture` | in a multi-culture world, this character is dressed from era prose alone |
| `wardrobe_culture_unknown` | a state points at a `cul_*` the world never declared |
| `wardrobe_without_culture` | the idiom was supplied to the call and not used |

Wearing **another** culture's dress is a story move, not an error — a disguise, an exile, a
marriage, a uniform issued by somebody else's army — so a foreign `culture_id` passes and the
state's `cause` says why.

## Appearance states

A state answers one question: **where in this story would this person visibly look different, and
why?** It is not a wardrobe catalogue, and its count is not a quality signal — the cheapest way to
raise "states per cast" is to invent appearances the story never shows.

Both failure modes are invisible to a count, so each state now carries a **`cause`**: the story
moment that produces it. An event, a need, weather, a new day, a change in standing. If no moment
can be named, the state does not exist.

| Flag | Meaning |
|------|---------|
| `cast_state_uncaused` | no story moment named — a wardrobe idea, not an appearance the piece will use |
| `cast_state_duplicate_appearance` | wardrobe *and* hair match another state — two rows, one drawing |

Hair counts as much as clothing: the pivotal image of one live source was the same qipao with the
ribbon untied, which is a different drawing and a different beat. Comparing garments alone called
that a duplicate.

Measured on one source, before and after:

| | cast | states | caused | notes |
|---|---|---|---|---|
| before | 6 | 16 | 0 | an unseen suitor in armour, court robes *and* a private-chambers robe; a servant "at rest" |
| after | 6 | 8 | **8** | one state per character per moment the story actually shows |

Sixteen states described *less* of the story than eight, because two thirds of them were dressing
characters for scenes that do not exist.

**Cast is never omitted.** The world phase is the only one that declares cast, so a character left
out cannot be recovered downstream — they vanish from the finished piece along with every moment
that needed them. A cast member is anyone who *interacts with the story*: acts, is acted upon, is
spoken to, delivers something, owns something, blocks something. A servant who carries one note is
cast; a rival named but never seen is cast. Scope governs how much of the story is shown, never who
exists in it — so no density band permits dropping one. Adding is the bounded direction: a character
the source does not imply may be introduced only where the creative-freedom tier allows invention.

## Continuity checks

Deterministic, no LLM. Flags land on `frame.continuity_flags` and roll up into `meta.continuity`.

| Kind | Codes | Window |
|------|-------|--------|
| Geometric (`graph/staging.py`) | `eyeline_same_side`, `axis_crossed` | beat |
| Appearance (`graph/continuity.py`) | `appearance_state_jump`, `appearance_age_jump`, `appearance_state_unknown`, `appearance_state_missing`, `appearance_state_age_mismatch`, `appearance_cast_unknown` | scene |
| Props | `prop_state_flicker` | scene |
| Atmosphere | `atmosphere_time_of_day_jump`, `atmosphere_weather_jump`, `atmosphere_light_jump` | scene |

Each check distinguishes intent from drift:

- A prop *changing* state between shots is the story happening; a prop oscillating is an error, so
  only reversion is flagged.
- A cast wardrobe change is legitimate when the beat declares it in `state_changes[]`.
- An atmosphere change is legitimate when the beat declares that channel in its own `atmosphere`
  overlay (or its `time_of_day`) — the prompt asks beats to bend the register, so a declared bend is
  intent. Only an undeclared change is flagged, which means the overlay silently lapsed.

## Setup

```powershell
cd "C:\Users\Nikoles\Documents\Story Atom\story atom"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # if needed; fill keys
```

Required env keys (see `.env.example`):

- `XAI_API_KEY` — world / story / scenes / beats (`XAI_MODEL=grok-4.3`)
- `DEEPSEEK_API` — frames (`DEEPSEEK_MODEL=deepseek-v4-flash`)

Never commit `.env`.

## Usage & cost calculator

Every LLM call stores **provider-reported** `prompt_tokens` / `completion_tokens` (plus DeepSeek cache hit/miss when present). Costs are computed in USD from published rates:

| Model | Input | Output |
|-------|-------|--------|
| **grok-4.3** (short, &lt;200k prompt) | $1.25 / 1M · cached $0.20 | $2.50 / 1M |
| **grok-4.3** (long, ≥200k prompt) | $2.50 / 1M · cached $0.40 | $5.00 / 1M |
| **deepseek-v4-flash** | cache hit $0.0028 / 1M · miss $0.14 / 1M | $0.28 / 1M |

Artifacts:

- `sandboxes/<id>/usage.json` — per-call tokens + cost, totals, by_provider / by_model / by_role
- `REPORT.md` — includes usage summary after package
- `status.json` → `usage_summary` for live UI

```powershell
python -m storyatom usage --project <project_id>
python -m storyatom usage --project <project_id> --recompute
python -m storyatom usage --project <project_id> --json   # full usage.json after table
# API: GET /v1/projects/{id}/usage
```

The CLI prints an **invoice** (SKU totals for cache-hit input, uncached input, output, tools), a **by-model** table (input/output tokens + $), and a project grand total. `usage.json` → `invoice` holds every line item + `by_sku` rollups; `status.json` → `usage_summary.invoice_sku_totals` mirrors SKUs for the UI.

```text
# example SKUs
xai.grok-4.3.input.cache_hit
xai.grok-4.3.input.uncached
xai.grok-4.3.output
deepseek.deepseek-v4-flash.input.cache_hit
deepseek.deepseek-v4-flash.input.cache_miss
deepseek.deepseek-v4-flash.output
tool.web_search
```

### Where the prompt cache breaks

`usage.json` says what a run cost. It does not say what the run *could* have cost, because
the expensive part is invisible to a token count: providers bill on a matching prefix, so a
block that never changes across forty calls is still paid forty times if one per-call line
sits in front of it. `scripts/audit_prompt_cache.py` measures that boundary.

```powershell
python scripts/audit_prompt_cache.py                  # static — the stack every call re-sends
python scripts/audit_prompt_cache.py sandboxes/<id>   # measured — a real run's prompt bundles
```

Static mode needs no run and no key: it builds the real system prompts from
`agent_prompts/` and prices the shared stack. Sandbox mode reads the `prompt_bundle.*.md`
artifacts a run already writes, reconstructs what went on the wire, and reports per phase
the true common prefix, which `##` block first diverges, and how many **stable bytes sit
behind that break** — the recoverable number. Chars-per-token is calibrated against the
provider's own `prompt_tokens` when `usage.json` is present, rather than assumed.

Findings and the ranked change list are in [`EFFICIENCY.md`](EFFICIENCY.md).

**The prompt is ordered by how often each block changes**, most stable first, because that
is what a provider bills on. The system message carries only run-stable text — shared
stack, role prompt, schema example — and per-call instruction travels as a `CALL DIRECTIVE`
block at the tail of the user message, declared binding in `context_contract.md`. A phase
whose source grid is a coordinate slice rather than the whole grid sets
`source_is_call_scoped=True`, so the slice moves behind the shared context instead of
diverging on the user message's first line. Measured on eight frames-shaped calls, that
took the cacheable prefix from 70% to 87% of the phase and cut stable-bytes-behind-the-break
by two thirds.

**A response shape is not a graph shape.** `schemas/frames_response_example.json` shows the
four keys the frames agent authors; `frames_graph_example.json` remains the contract for
`normalize_*` and the wiki. The graph example demonstrated seventeen keys of which the
pipeline overwrites eleven — 61% of the example was shape the model must not author, paid
for on input and returned at output rates on the one phase where output dominates.

## CLI

```powershell
# Full run (intake + pipeline)
python -m storyatom run samples\short_story.txt --name blue-door --freedom balanced

# Intake only, then run later
python -m storyatom intake samples\short_story.txt --name blue-door
python -m storyatom run --project blue-door

# Ordered partial plan (omitted dependencies must already exist for an existing project)
python -m storyatom run --project blue-door --phases scenes beats frames package

# Rebuild graph + wiki without LLM
python -m storyatom package --project <project_id>

python -m storyatom status --project <project_id>
python -m storyatom usage --project <project_id>
```

## Web intake

```powershell
python -m storyatom serve
# open http://localhost:8787
```

API:

- `POST /v1/projects` multipart (`name`, `creative_freedom`, `scope`, `phases`, `files`); `phases` is `full` or a comma-separated canonical phase plan
- `GET /v1/projects` — project selection list
- `GET /v1/projects/{id}`
- `GET /v1/projects/{id}/graph`
- `GET /v1/projects/{id}/story_atom` — plan alias of the coalesced graph
- `GET /v1/projects/{id}/wiki.pdf`
- `GET /health`

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Sandbox layout

Agents and scripts may write only under `sandboxes/<project_id>/`. Intake `raw/` is immutable after accept. See plan / `storyatom/sandbox/paths.py` for fixed relative paths.
