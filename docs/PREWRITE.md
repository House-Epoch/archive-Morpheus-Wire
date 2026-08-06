# Prewrite — generate the source the pipeline wishes it had

*Status: **proposal**. Nothing here is built. Opened to be tackled after PR #22.*

## The problem it solves

This pipeline is at its best when a fact is **findable** and at its worst when one call has to
find something *and* decide something at the same time. The repo has measured that once:

> This phase was being asked to segment a long source *and* find several hundred spoken lines
> inside it while doing so; measured, the second job lost — a comic recorded 15 of 468 and
> another 39. Finding them is mechanical, so it is done here and the agent is left with the part
> that is not: deciding which scene each line belongs to.
>
> — `EFFICIENCY.md` §8

That fix works because the source *contains* the lines. When the source is a pitch, a treatment or
a two-page outline, there is nothing to locate: under BALANCED and CREATIVE the agents invent the
material as they go, each call inventing its own slice. Three consequences, all of which this repo
has hit:

1. **Authored dialogue has no coordinates.** `dialogue_contract.md` requires pointing at source
   rather than retyping, "because coordinates cannot drift" — but a line an agent writes has
   nothing to point at, so it travels as retyped text through every later phase. The rule that
   makes quoted dialogue verbatim-by-construction simply does not apply to invented dialogue.
2. **Invention is distributed and uncoordinated.** Scenes invent a moment, beats invent the
   business inside it, frames invent what it looks like. Nothing holds the whole invented story at
   once, so it cannot be read back for coherence before it is decomposed.
3. **Coverage has no denominator.** `dialogue_coverage.py` can say "412 of 468 placed" only when
   468 is knowable in advance. For invented material the denominator is whatever the last phase
   happened to write, so the audit can only compare phases to each other, never to an intent.

## The proposal

Insert a **prewrite** phase that writes the full story once, as prose, with the graph's canonical
ids marked inline and dialogue blocked out — producing a document that the existing mechanical
extraction can read losslessly.

The writer is not inventing names or entities. World has already minted every `cast_*`, `loc_*`,
`subloc_*`, `prop_*`, `fac_*` and `cul_*`; story has already declared narratives, `ke_*` key events
with their weight, and character arcs. Prewrite **spends** those declarations and writes the story
they imply — which is the same discipline every downstream phase is already held to
(`output_mandate.md`, Rule 4: "if it is already declared, you are selecting, not minting").

The output becomes a source grid like any other. Everything after it — excerpt coordinates, the
dialogue index, `sn` scene ranges, `fill_dialogue_lines` — works unchanged, because it is reading a
document rather than a summary.

### Inline marking

The tag vocabulary already exists and is already computed: `graph/naming_report.json` and the
`## DECLARED NAMES` block list every handle that resolves to every id, plus the ones that resolve
to nobody. Prewrite writes against that list, and the parse validates against it — a tag naming an
id that was never declared is a hard error, not a guess.

Sketch, not a decided syntax:

```
INT. TWIN MOON FALLS — LOWER POOL            {loc_twin_moon_falls / subloc_lower_pool}

[cast_lyra] crouches at the water's edge, the [prop_compass] open in her palm.

    LYRA {cast_lyra}
    It's warm.

[cast_lyron] does not answer. He is watching the treeline.
```

Requirements on whatever syntax is chosen:

- Unambiguous to parse, and not collidable with ordinary prose punctuation.
- Every tag validates against the declared id set; unknown ids fail the phase.
- Speaker cues carry their `cast_*` id explicitly, so `naming.py` resolution is a check rather
  than a guess.
- Dialogue is delimited such that `spoken_text` extracts the words and nothing else — no
  attribution tags, no action lines. That boundary is already the rule
  (`scene_agent.md`: "a `dg` excerpt covers the spoken words and nothing else").

## The open question: where it goes in the plan

This is the decision the design turns on, and it is not settled.

**Option A — `world → story → prewrite → scenes`**
Scenes segment the prewritten document. Every coordinate in the run points at one text, and the
scene phase gets the job it is actually good at: segmenting a real document. The cost is that
scenes no longer see the original source's own structure cues.

**Option B — `world → story → scenes → prewrite`**
Scenes give the skeleton and prewrite fills it in, which is the more natural authoring order and
keeps the original's structure. The cost is real: every `sn` and `dg` coordinate scenes minted
points at the *original* source, while the text everything downstream needs is in the prewritten
document. The grid would have to be rebuilt and scene ranges re-anchored afterwards, and any
coordinate that fails to re-anchor is a silent loss of exactly the kind this repo keeps finding.

Option A is the cheaper design. Option B is the better authoring order. Not decided.

## Constraints any implementation must satisfy

- **STRICT freedom does not prewrite.** "Adhere to the source completely" is meaningless when the
  source is generated. Prewrite is a BALANCED/CREATIVE affordance; STRICT keeps the original and
  the current behaviour.
- **One source of truth per run.** If a prewritten document exists it is *the* source, recorded as
  such in the run, and the original is kept as provenance. Two documents both quotable is how two
  phases end up quoting different text for one line.
- **The prewrite is authored; the extraction is mechanical.** No agent parses the marked document —
  `graph/` does, exactly as `find_dialogue_candidates` does today.
- **Ids are spent, never minted.** Prewrite may not introduce an entity. If it needs one that does
  not exist, that is a world-phase gap and should be reported as one.
- **It must pay for itself.** A full-story generation is a large call. The claim is that it removes
  distributed re-invention downstream and converts invented dialogue into locatable dialogue; that
  claim is measurable — dialogue coverage against a known denominator, and delivered bytes per
  downstream call — and should be measured before the phase is made default.

## Relationship to the dialogue id work

Prewrite makes the `dlg_*` identity chain (`coordinates → dlg_id → speaker → placement`) apply to
*all* dialogue rather than only to dialogue the source happened to contain. The two are
independent — the id chain is worth building without prewrite — but prewrite is what makes it
universal.

## Not urgent

The agents currently do this job acceptably. This is filed so the design is written down while the
reasoning is fresh, not because anything is failing today.
