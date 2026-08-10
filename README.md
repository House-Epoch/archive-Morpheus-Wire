# Story Atom v1.5

A local agent sandbox that reads a story — prose, script, PDF, photographs — and turns it
into a graph you can look at, argue with and edit: every character, place, object, line,
event, scene, beat and frame, each one addressable, each one pointing back at the rows of
source it was read from.

v1.5 is a rebuild, not a release. v1 worked and produced a wiki PDF, and two things about
how it worked turned out to be wrong at the root:

- **One agent doing ten jobs works at low resolution.** v1's `world` phase declared cast,
  locations, props, cultures, species and the visual register in one call, then a later
  `enrich` phase re-described what it had declared — from the world phase's *paraphrase*,
  not from the source. The handoff was lossy by construction.
- **Code was judging content.** `normalize.py` was 2,845 lines of id correction, entity-slot
  coercion, alias migration, placeholder detection and shape repair. Every line of it was
  the pipeline quietly deciding an agent had been wrong, and none of it was visible
  afterwards.

v1.5 gives each agent **one job at full resolution including the description**, and deletes
the repair layer entirely. What replaces it is not a better repair layer. It is a store that
records what the agent said, verbatim, and a report that says where the graph disagrees with
itself.

---

## The three constraints

Everything in the codebase answers to these. They are worth reading before the code, because
most of what looks like a missing feature is one of them being enforced.

### 1 · The mechanical layer may move, never judge

The rule is not *no code*. It is that **code has no authority over content**.

| Verb | May | May not |
|---|---|---|
| **Normalize** | reflow to fixed-width rows, preserve indent, concatenate at stable offsets, assign coordinates | decide what a scene break is, strip "noise", detect speakers, classify anything |
| **Slice** | assemble a payload from declared graph position | rank by relevance, similarity-search, summarise to fit, "smart" trim |
| **Call** | retry on transport failure, time out, bound concurrency, route providers | retry because the answer *looks wrong* — that is a judgment, and judgments come from agents |
| **Store** | write verbatim, append to an index, record ids and coordinates exactly as given | correct ids, coerce shapes, fill defaults, normalise spelling, dedupe, migrate aliases |
| **Rehydrate** | literal lookup and substitution | guess when an id is missing — leave the raw token visible instead |

There is one legitimate exception, and only because it reports rather than edits: marking a
node **stale** when something upstream of it changed. Marked, never cascaded.

The honest trade: a code check is cheap, deterministic and never wrong about what it can
measure. An agent check is expensive, non-deterministic and can miss. What you buy is that
**nothing is ever silently corrected** — and a wrong answer you can see beats a wrong answer
a validator smoothed into a plausible one.

### 2 · Coordinate-normalized source

Intake reflows every source to fixed-width rows — 72 characters, `r0001`, `r0412c04` — and
writes `source/grid.txt` beside the JSON. Every claim any agent makes points in and out of
the source by row and column. Coordinates and entity ids are the **two universal join keys**,
and they are what let six lenses read the same source in parallel, blind to each other, and
still compose with nobody reconciling them.

Two kinds of citation, and every agent states which it emits. **Extent** — *the thing is
here*; the range **is** the item. **Evidence** — *I read this from here*; the range is what
the claim rests on. Dialogue and chronology emit extents. Cultures, lore and themes emit
evidence. Authored dialogue emits evidence and never extent, because a line the source never
contained cannot claim to be in it.

### 3 · Read full, write pointer

`dialogue_agent` extracts every spoken line into one registry. Every agent after it reads
that registry **in full** and is instructed to **write** in `dlg_` ids. The package layer
substitutes the real lines back at render time.

Four things fall out of it at once. Comprehension stays intact, because the agent read the
actual words and knows what a line weighs before placing it. Drift becomes impossible,
because the output is a pointer and there is nothing to reword. Output collapses to a
fraction of its prose size. And **a dropped item is visible**: an id that appears in no
output was dropped, readable with no code at all.

It generalises past dialogue. Every declaration lens mints a vocabulary, and everything
downstream reads registries whole and writes in ids.

---

## The wave model

A **wave** is a set of agents that share one payload. Not a stage of a cascade — a cache
unit. Segments 1–8 of the prompt are byte-identical for every call in a wave, `prefix_hash`
proves it, and the runner stops the run if two calls of one fan-out disagree.

```mermaid
flowchart TD
    I[Wave 0 · Intake · mechanical] --> W1

    subgraph W1[Wave 1 · The ground · source only]
        AE[aesthetic_agent]
        VI[visuals_agent]
        CU[cultures_agent]
        SP[species_agent]
    end
    W1 --> W2

    subgraph W2[Wave 2 · Entities · full descriptions]
        CA[cast_agent]
        LO[location_agent]
        PR[prop_agent]
    end
    W2 --> DL[Wave 2.5 · dialogue_agent<br/>alone · mints the vocabulary]
    DL --> W3

    subgraph W3[Wave 3 · Lenses · 6 parallel, blind to each other]
        CH[chrono_agent<br/>scope-sensitive]
        RE[relation_agent]
        FA[faction_agent]
        NA[narrative_agent]
        TH[thematic_agent]
        LR[lore_agent]
    end
    W3 --> DX[Wave 3.2 · dlgx_agent<br/>authors what the source narrated<br/>deepseek · NOT CALLED under STRICT]
    DX --> W35

    subgraph W35[Wave 3.5 · Cross-reading · reads wave 3]
        AR[arc_agent]
        VW[viewer_agent]
        MO[movement_action_agent]
        ST[states_agent]
    end

    W35 --> SEAM{{scope decides}}
    SEAM -->|film| SC[Wave 4 · scene_agent]
    SEAM -->|trailer| CT[Wave 4 · cuts_agent<br/>branch ends here]
    SEAM -->|comic| PG[Wave 4 · page_agent]

    SC --> BT[Wave 5 · beat_agent]
    PG --> PN[Wave 5 · panel_agent]

    BT --> FR[Wave 6 · frame_agent]
    PN --> FR
    CT --> FR

    FR --> W7
    subgraph W7[Wave 7 · Frame lenses · per scene / page / cut]
        BL[blocking_agent]
        AT[atmosphere_agent]
        SF[sfx_agent]
        TR[state_tracker_agent]
    end

    W7 --> PK[Wave 8 · Package · mechanical]
    AS[assistant_agent<br/>outside the waves · edits the graph] -.-> W3
    PK -.-> AS
```

Twenty-nine agents. Waves 0 and 8 are mechanical and make no calls.

### Why the role prompt goes at position 7

This is counterintuitive and it is the whole trick. A per-agent **system** prompt at
position 1 breaks the shared prefix, and every agent in the wave then pays full price for the
source. So there is one generic system prompt for every agent in the system and the role goes
in the *user* turn at segment 7. Six lenses over one wave cost one cache write and five cheap
reads instead of six full reads.

| # | Segment | Varies by |
|---|---|---|
| 1 | generic system framing | never |
| 2 | the normalized source | project |
| 3 | wave-1 registries | wave |
| 4 | wave-2 registries | wave |
| 4b | `dialogue_extract` · `authored_dialogue` | wave |
| 5 | wave-3 registries | wave |
| 6 | the cut so far | wave |
| 7 | **role prompt** | agent |
| 8 | output mandate and shape | agent |
| 9 | the per-item slice | call |
| 10 | the ask — one line | call |

**Fan-out varies the ask, not the payload.** Four hundred frames is one cache write plus
three hundred and ninety-nine reads. And a fan-out is never fired cold: the first call runs
alone and the rest launch only after it returns, because launching all four hundred at once
means all four hundred miss the cache the first one had not yet written.

This inverts v1's slicing rule, which said to give each call only its node, its ancestors and
a source excerpt. That was written when a slice was how you controlled cost. With prefix
caching the arithmetic flipped: **N different slices cost N full reads; N identical payloads
cost one.** Focus still matters — it now comes from the ask rather than from omission.

### Scope supplies a logic, never a limit

Tell `chrono_agent` "at most 300 events" and it stops at 300 with the last third of the
source unindexed and nothing able to tell you. A count ceiling on an index is a licence to
drop, and a truncated index looks exactly like a finished one.

So scope does not cap the count. It supplies an `event_grain_directive` that defines **what
one event is**. Same source, different unit, complete coverage either way, and the count is a
consequence rather than a target.

| Scope | Wave 4 | Wave 5 | Frame unit | Banded containers |
|---|---|---|---|---|
| full-feature | `scene_agent` | `beat_agent` | `evt_` | scene 16–120 · beat 5–20 · evt 2–6 |
| feature-length | `scene_agent` | `beat_agent` | `evt_` | scene 24–70 · beat 5–14 · evt 2–5 |
| short-film | `scene_agent` | `beat_agent` | `evt_` | scene 6–18 · beat 4–10 · evt 2–4 |
| comic | `page_agent` | `panel_agent` | `panel_` | panel 3–7 |
| trailer | `cuts_agent` | *(skipped)* | `cut_` | movement 4–8 · cut 20–40 |

Bands govern **authored containers only**. There is no band on a lens, and `RunPolicy.band`
raises if you ask for one — it has to be impossible to request, not merely discouraged. Note
what the comic bands: panels, not pages. An issue is as long as what it has to say, and a
page count taken from the format padded a short story and truncated a long one.

A trailer skips wave 5 entirely rather than getting a stand-in. The scene → beat → frame
cascade *manufactures chronology*, and a trailer exists to break it.

---

## The store, and why SQL rather than files

v1 kept the graph in JSON files and coalesced them at the end. v1.5 keeps it in SQLite at
`sandboxes/<project>/store.db`, and the markdown is a **projection** of the database rather
than the other way round.

Files could not answer the questions that turned out to matter:

- *What did this node look like before the re-run?* Files overwrite. The store versions: a
  re-run appends, the previous row stays with `is_current = 0`.
- *Who wrote this field, and when?* Every field-level write leaves a `patches` row with its
  author and its before-value. The audit trail is not a log beside the data; it is the data.
- *Did a human edit survive the agent that owns this node running again?* This is the one
  that decides whether conversational editing is real. `write_node` on an existing cid
  supersedes it, and **every field named in the superseded version's `locked[]` is carried
  forward unchanged**, over the top of whatever the re-running agent wrote. The agent is not
  blocked; it is overruled, and the patch row says so. Without this, editing is theatre —
  patch a node, re-run its wave, lose the edit. Nobody edits a document that forgets.
- *What points at nothing?* `dangling()` is one query. In a file layout it was a graph walk
  somebody had to remember to run.

Four tables: `nodes`, `edges`, `patches`, `tags`. `fields` holds the agent's JSON exactly as
it was returned. If an agent wrote a malformed cid, the store holds the malformed cid and the
report names it.

### The document map

`map/<type>/<cid>.md` — one page per node, YAML frontmatter of the typed fields,
`[[wikilinks]]` for every edge, then the prose body. Point Obsidian at it and the graph is a
wiki you can walk.

It is **read-only**. Editing the markdown does not flow back, because two write paths into
one graph is two graphs. `ask` and `apply` are the write path.

```
python -m storyatom map --project <id>
```

### The id grammar, and the failure class it kills

Two identities per node. `guid` is a UUIDv7, belongs to the store, never appears in a prompt,
and never changes. `cid` is the short readable handle — `cast_ren` — belongs to the declaring
agent, appears in every prompt, and re-slugs on rename with `cid_history[]` keeping the old
handle resolvable.

Three forms, and which applies is a property of the namespace rather than a choice:

```
<prefix>_<slug>              named      cast_ren · loc_harbour · thm_ledger_debt
<prefix>_<NNNN>              ordinal    dlg_0042 · chr_0117 · scene_0012
<prefix>_<owner>_<slug>      owned      state_ren_oilskin · mode_lantern_broken
<prefix>_<owner cid>_<NNNN>  owned      frame_scene_0012_0001 · mov_chr_0031_0001
                             sequence
```

The fourth form exists because a bare ordinal cannot be minted by parallel calls that
cannot see each other. Fourteen `frame_agent` calls, one per scene, each counted
`frame_0001` upward from its own local counter; the store correctly read each re-used id
as a new version, so 212 frames became 70 and `frame_0001` was written eleven times, with
every call reporting no problems. An owned sequence is scoped to the one thing a blind
call does know — its own target — and where the node lands in the finished piece became a
field, `delivery_order`, because it was never something such a call could put in an id.

The owned form is the one worth arguing for. v1 had to state repeatedly, in prompt after
prompt, that *a state belongs to one character* — and models put `state_oilskin` on the wrong
person readily, because the name fit the moment. Under owner-scoping the id is
`state_ren_oilskin`, and assigning it to `cast_sett` is **self-evidently wrong on sight**. No
validator, no check. The convention does it.

Collisions disambiguate by meaning, never by counter: two characters called Ren become
`cast_ren_harbourmaster` and `cast_ren_smith`, not `cast_ren_1` and `cast_ren_2`. A counter
tells a later agent nothing and makes every downstream reference unreadable.

**One lens owns one namespace.** No two agents mint the same prefix, which is what makes a
fully parallel wave safe — and it is what replaced v1's id-normalisation code, because there
is nothing to reconcile.

At wave 7 the same rule applies one level down: `blocking_agent` patches `position`,
`atmosphere_agent` patches `light` and `weather`, `sfx_agent` patches `sound`,
`state_tracker_agent` patches `state`. Disjoint fields, so four lenses patch the same frame
node in parallel with no merge step.

### `dlg_` and `dlgx_` are never merged

Under BALANCED and CREATIVE, `dlgx_agent` writes dialogue for scenes the source only
narrated. Those lines live in their own namespace and the package layer may not flatten the
two together. Collapse them and two things break at once: a STRICT run can no longer be
checked by reading whether a namespace that should be empty is empty, and a coverage read
counts invented lines as source coverage. Every rendered view marks an authored line as
authored.

Under STRICT, wave 3.2 is **not called at all** — not called and returning nothing. It is the
only wave a freedom tier gates, and the distinction matters: an agent that ran and chose to
emit nothing is indistinguishable from one that ran and drifted.

---

## Gates, and why 3.5 is the one that pays for itself

A run can stop after any wave. The gate that earns its interruption sits after **3.5**:
roughly twenty calls sit above it, hundreds to thousands sit below it, and it is the last
scope-independent point in the pipeline. Reviewing twenty calls before authorising two
thousand is not a process bolted on — it is a seam the pipeline already has.

**A gate that shows six registries and a good intention is not a gate.** So the payload
carries four things a person can read in one sitting:

- the wave's new nodes, as document-map pages
- **the report** — `assistant_agent`'s cross-reading, which the gate *calls for* rather than
  waits to receive, because `contradiction_agent` is retired and nothing else produces it
- every pointer with no node at the other end
- every stretch of source no extent claims

The report hunts six things and nothing else: dangling references, coordinate collisions,
unclaimed source, timeline disagreements inside one lane, mis-tiered cast (an extra who
spoke), and register conflicts between the aesthetic and visual readings.

Nothing in it is scored, ranked or thresholded. The next person to touch that file will want
to fix its noise with a `severity: int`, and the reason not to is written at the top of it:
**the filter is the directive.** Report a disagreement when acting on one reading rather than
the other would change what gets drawn. A count is not a quality signal, and a rank invites a
reader to stop partway down a list whose tail was never ordered by anything real.

```powershell
python -m storyatom gate --project <id> --wave 3.5            # read it
python -m storyatom gate --project <id> --wave 3.5 --resume   # release it
```

Resuming is a file, not a flag: a run that stopped at a gate is a run somebody walks away
from, and `gates/<wave>.json` records both what they were shown and that they said go.

---

## Conversational editing

The assistant sits outside the wave model and authors nothing. It has four tools over the
store — `search` (structured, try it first), `grep` (text, returns coordinates), `link`
(edges), `edit` (one field, one node, one call) — plus a propose/apply pair.

`ask` resolves a sentence to a patch set and **applies nothing**. It prints what it would
write, every other honest reading of the same sentence, and what a write there would reach:

```powershell
python -m storyatom ask --project <id> "cast_ren's coat is oilskin, not wool" \
    --field material --value oilskin
python -m storyatom apply --project <id> --patchset ask_0001
```

Three refusals hold, and they are the same refusal three times.

**It never picks between readings for you.** Ambiguity is the normal condition of the input,
so a proposal names every node that could satisfy the request and says which it would pick.
`alternatives` are never silently dropped — the failure being guarded against is a confident
resolution the person never learns was a choice.

**It will not read a value out of your sentence.** `--value` and `--value-json` supply it
explicitly. Without one, the proposal resolves the node and the field, every `after` is
unresolved, and `apply` refuses. Deciding what "make her colder" means is the mechanical
layer judging content.

**It mints no ids.** Where something must exist that does not, the answer is a scoped re-run
of the lens that owns that prefix.

`apply` locks every field it writes and then marks the dependents stale — **marked, never
cascaded**, so one adjective does not become two thousand calls. Stale is the one flag the
mechanical layer sets, and it is only legitimate because it moves and reports rather than
deciding.

---

## Model assignment

**Strong where it is irreversible, cheap where it is constrained.** Model tier tracks
decision authority; cost happens to fall the same way.

| Wave | Agents | Tier | Why |
|---|---|---|---|
| 1 | aesthetic · visuals · cultures · species | grok 4.3 | irreversible ground, cultural nuance |
| 2 | cast · location · prop | grok 4.3 | declaration is permanent; an omission cannot be recovered downstream |
| 2.5 | dialogue | grok 4.3 | indirect-speech detection is the subtlest instruction in the system |
| 3 | chrono · relation · faction · narrative · thematic · lore | grok 4.3 | interpretation, and declaration that is still irreversible |
| **3.2** | dlgx | **DeepSeek V4** | composing inside a specification — see below |
| 3.5 | arc · viewer · movement_action · states | grok 4.3 | judgment, and manner is judgment |
| 4 | scene · cuts · page | grok 4.3 | scope adherence and act shape |
| **5** | beat · panel | **DeepSeek V4** | elaborates a supplied event list under a band |
| **6** | frame | **DeepSeek V4** | the most constrained call in the system and the largest fan-out |
| 7 | blocking · atmosphere · sfx · state_tracker | grok 4.3 | a patch is small, but continuity across a chunk is judgment |

Waves 5 and 6 are cheap because by then the agent is handed the entities, the geometry, the
palette, the motion with its phases, the wardrobe and the dialogue ids. Everything the
picture is *of* has been decided upstream; what is left is how to shoot it. That is where
cost compounds, because a wave-6 call authors one to three frames for every event in its
scene — an `evt_` is the unit of happening, a `frame_` is the unit of rendering, and under
comic and trailer the multiplier is one because a panel and a shot are each already a
single picture.

Wave 3.2 is the same argument rather than an exception to it: `dlgx_agent` gets the speaker's
four voice qualities and the whole dialogue extract as worked examples, so it is composing
inside a specification, and its failure is legible by eye against that extract. Putting it
there also pays the DeepSeek cache write that waves 5 and 6 used to pay cold — its payload is
built to be a prefix of theirs.

Wave 7 looks cheap and is not. And the reason entity work is not on the cheap tier is a live
failure worth keeping in the file: on a Chinese setting with a photograph of a red
crane-embroidered qipao, v1's DeepSeek enrich phase returned a **kimono** with tabi socks,
geta and hakama, embroidered with peonies. Internally consistent, faithful to the prose's one
loose use of the word "kimono", and contradicted by the picture. Waves 1 and 2 own exactly
that class of decision now, and they are permanent.

### Images are source, and nothing after wave 2 sees pixels

Images supplied with a project ride in the payload at waves 1 and 2 and are read natively.
Each lens reads only its own kind: a face is `cast_agent`'s, a street is `location_agent`'s,
a garment is `cultures_agent`'s, grade and grain are `aesthetic_agent`'s. By 2.5 an image has
become nodes, and `context.build` raises if images are passed to a later wave.

This is what resolves the qipao case correctly, and it is also why the three DeepSeek waves
are safe: DeepSeek rejects image parts outright, and all three sit well past the last wave
that reads one.

A model tier is a name, not a model id. `AgentSpec.model` carries `grok-4.3` or `deepseek-v4`
and config resolves it to whatever is currently serving that tier, so retiring a model is one
env var rather than an edit to twenty-nine agent specs.

---

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # then fill the keys
```

Required env keys:

- `XAI_API_KEY` — waves 1, 2, 2.5, 3, 3.5, 4 and 7 (`XAI_MODEL=grok-4.3`)
- `DEEPSEEK_API` — waves 3.2, 5 and 6 (`DEEPSEEK_MODEL=deepseek-v4-flash`)

A missing key stops the run before the first call, naming the variable to set. v1 fell back
to the other provider here, which turned an unset env var into a run that finished, reported
success, and had answered every DeepSeek wave on grok — a difference no artifact recorded.

Never commit `.env`.

---

## CLI

```powershell
# Wave 0 — mechanical, no LLM
python -m storyatom intake samples\short_story.txt --name blue-door

# Waves 1..8, stopping at the 3.5 gate by default
python -m storyatom run --project blue-door

# Some waves only, in the order given
python -m storyatom run --project blue-door --waves 4 5 6 7

# Gate somewhere else, or nowhere
python -m storyatom run --project blue-door --gate 1 3.5
python -m storyatom run --project blue-door --gate none

# Read a gate, then release it
python -m storyatom gate --project blue-door --wave 3.5
python -m storyatom gate --project blue-door --wave 3.5 --resume

# Propose an edit; applies nothing
python -m storyatom ask --project blue-door "cast_ren's coat is oilskin" --field material --value oilskin
python -m storyatom apply --project blue-door --patchset ask_0001

# Projections. Neither makes a call
python -m storyatom map --project blue-door
python -m storyatom package --project blue-door

python -m storyatom status --project blue-door
python -m storyatom usage  --project blue-door
```

`--freedom` and `--scope` are set at intake and read off the project afterwards; passing them
to `run` overrides for that run. `--waves` is taken verbatim, including an order nobody would
run on purpose — a name that is not a wave is reported rather than corrected.

## Web service

```powershell
python -m storyatom serve
# http://localhost:8787
```

Deliberately small: it is a way to look at a sandbox from a browser, not a second
implementation of the pipeline. A run started through it goes through the same function the
CLI calls.

- `POST /v1/projects` multipart (`name`, `creative_freedom`, `scope`, `waves`, `gate`, `files`)
- `GET /v1/projects` · `GET /v1/projects/{id}`
- `GET /v1/projects/{id}/graph` — `project_graph.json`
- `GET /v1/projects/{id}/map` · `GET /v1/projects/{id}/map/{type}/{cid}`
- `GET /v1/projects/{id}/gates` · `GET /v1/projects/{id}/gates/{wave}`
- `GET /v1/projects/{id}/wiki.pdf` · `GET /v1/projects/{id}/report`
- `GET /v1/projects/{id}/usage` · `GET /health`

Editing is not exposed over HTTP. `apply` requires a person approving a patch set by id, and
a text box in front of that would be a write path in front of the approval it exists to
require.

---

## Usage & cost calculator

Every call stores **provider-reported** `prompt_tokens` / `completion_tokens`, plus DeepSeek
cache hit/miss where present. Costs are computed in USD from published rates:

| Model | Input | Output |
|-------|-------|--------|
| **grok-4.3** (short, &lt;200k prompt) | $1.25 / 1M · cached $0.20 | $2.50 / 1M |
| **grok-4.3** (long, ≥200k prompt) | $2.50 / 1M · cached $0.40 | $5.00 / 1M |
| **deepseek-v4-flash** | cache hit $0.0028 / 1M · miss $0.14 / 1M | $0.28 / 1M |

```powershell
python -m storyatom usage --project <id>
python -m storyatom usage --project <id> --recompute
python -m storyatom usage --project <id> --json
# API: GET /v1/projects/{id}/usage
```

The CLI prints an **invoice** — SKU totals for cache-hit input, uncached input, output and
tools — a by-model table, and a grand total. `usage.json` → `invoice` holds every line item;
`by_role` is keyed by agent name, so a wave's cost is the sum of its lens rows.

```text
xai.grok-4.3.input.cache_hit
xai.grok-4.3.input.uncached
xai.grok-4.3.output
deepseek.deepseek-v4-flash.input.cache_hit
deepseek.deepseek-v4-flash.input.cache_miss
deepseek.deepseek-v4-flash.output
```

### Where the prompt cache breaks

`usage.json` says what a run cost. It does not say what the run *could* have cost, because
the expensive part is invisible to a token count: providers bill on a matching prefix, so a
block that never changes across forty calls is still paid forty times if one per-call line
sits in front of it.

v1.5 makes that failure loud rather than measurable after the fact. Every call reports the
`prefix_hash` of segments 1–8, every call of a fan-out must report the same one, and a
mismatch **stops the run** — it is a bug in payload assembly, and there is no safe way to
carry on with it. The symptom otherwise is nothing at all except the bill, forever, with
nothing in any artifact to say what happened.

`scripts/audit_prompt_cache.py` measures the boundary against a real run's prompt bundles.
Findings and the ranked change list are in [`EFFICIENCY.md`](EFFICIENCY.md).

---

## Sandbox layout

Agents and scripts may write only under `sandboxes/<project_id>/`. `intake/raw/` is immutable
after accept, and `SandboxProject.resolve` rejects any path that escapes the project root.
`storyatom/sandbox/paths.py` names the layout for the CLI and the service; a few modules
transcribe their own paths from contract §11 directly rather than importing them, on the
grounds that §11 is the spec they answer to.

```
sandboxes/<project>/
  store.db                     the source of truth
  intake/manifest.json
  intake/raw/                  immutable after accept
  source/grid.json
  source/grid.txt              fixed-width, the coordinate substrate
  source/assets/
  map/<type>/<cid>.md          the document-map projection (read-only)
  agents/wave_<w>/<agent>/     prefix.md, one prompt + output + usage per call
  agents/wave_<w>/<agent>/<scope>/   the same, per medium, at a wave the medium branches at
  asks/<id>.json               a proposed patch set, awaiting a person
  gates/<wave>.json            what somebody was shown, and whether they released it
  graph/project_graph.json
  wiki/project_wiki.pdf
  status.json  usage.json  REPORT.md
```

Every call's prompt and its verbatim response are on disk. Segments 1–8 are written **once
per agent** to `prefix.md`, because the prefix assertion has already proved they are
byte-identical across the fan-out and four hundred copies of the manuscript would be storage
spent restating it.

One project holds every medium, so at a wave the medium branches at — waves 3 through 7 —
each cut's calls land under a scope directory of their own. Waves 1, 2 and 2.5 stay
unscoped: one call happened there, and a scope directory would claim four. A run that
declared no `--scope` writes exactly the paths it always wrote. `scripts/run_scopes.py`
ends a run by checking that no path was written by two media and saying so.

## Tests

```powershell
python -m unittest discover -s tests
```

No network. The wave-runner and CLI tests substitute the provider and nothing else — a test
that mocked the store or the runner would prove only that the test agrees with itself.

## Where the design lives

The design notes are vendored into the repo and are the source of truth the code answers to:

- [`docs/v1.5_contract.md`](docs/v1.5_contract.md) — the binding interface spec
- `agent_prompts/design/Pipeline_v1.5.md` — the constraints and the wave diagram
- `agent_prompts/design/Architecture_v1.5.md` — the store, editing, gates
- `agent_prompts/design/Context_Assembly_v1.5.md` — payload order, model tiers
- `agent_prompts/design/Canon_and_Naming_v1.5.md` — ids, tags, the standing instruction
- `agent_prompts/design/Agent_Roster_v1.5.md` — every agent, namespaces, fan-out
- `agent_prompts/notes/<agent>.md` — the per-agent note each role prompt is written from

Every agent note answers six questions, and the fourth is not optional: **the failure mode,
named explicitly.** Naming *how this will go wrong while looking reasonable* is a stronger
guardrail than a list of permissions, and it is the single most transferable idea v1
produced.
