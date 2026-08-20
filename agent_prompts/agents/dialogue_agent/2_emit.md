## What you emit

The worked JSON in the output mandate demonstrates fields and envelope only. Its ids
and coverage rows are not an allocation for this call. Segment 9's printed `dlg_` range
and source-row slice override every illustrative number in the example.

One dialogue extract, in source order, one entry per delivery.

| Field | Contents |
|---|---|
| `cid` | a `dlg_` ordinal from the exclusive range printed in your slice; increment in source order inside this call |
| `speaker` | a `cast_`, `xtr_` or `crd_` id — whoever the registry holds. **Absent** where it holds nobody |
| `speaker_gap` | the source's own expression for the speaker, plus the coordinate of its first use — written **only** where `speaker` is absent |
| `addressee[]` | `cast_`, `xtr_` and `crd_` ids where the source establishes them |
| `line` | text taken **verbatim** from the source. Which text depends on `mode` — see below |
| `extent` | coordinate range |
| `mode` | `quoted` · `indirect` · `implied` · `thought` · `written` · `sung` · `narration` |
| `voice_source` | **narration entries only** — `identified` · `selected` · `none` |
| `distance` | **narration entries only** — interior · close · observational · omniscient · documentary |
| `tense` | **narration entries only** — and whether it holds |
| `access` | **narration entries only** — which `cast_` ids this narrating position can enter, **and where it demonstrably cannot** |
| `attribution` | `tagged` · `alternation` · `context` · `inferred` · `unnamed` — how the speaker was reached |
| `tone` | the emotional register of **this** delivery |
| `delivery` | how it is said — volume, pace, interruption, what it is doing to the listener |
| `overlaps[]` | the `dlg_` ids this line is spoken over, absent where it is not |

Beside `nodes[]`, close your answer with one `coverage` object. It is described under
*Covering your complete source slice*.

### The modes, worked

Four of the seven carry the whole job, and the run that failed used one of them.

**`quoted`** — the source puts the words in the speaker's mouth and you can read them. A speaker tag, a dialogue block, a pair of quotation marks, a dash: the presentation varies and none of it matters. What makes a line `quoted` is that **the words on the page are the words the person said**.

**`indirect`** — the source reports the saying and gives you the narrator's paraphrase of the words. *She told him she would not go.* *He explained the rules.* *An old shopkeeper shouted that running would not make the ship arrive twice.* Somebody spoke, the source says roughly what they said, and it did not stop to quote them. This is the mode a run that reads punctuation returns zero of.

**`implied`** — the source states that an exchange happened and withholds its words entirely. *They argued for most of an hour about the crossing.* *A singer called for partners to change.* *The whole terrace answered.* *He muttered something about preventable deaths.* There is a saying here, there is a sayer, and there are no words. Write the entry anyway: what it records is that speech occupied this stretch of the source, which is a fact every downstream lens needs and none of them can recover.

**`narration`** — the telling itself, as a voice and a position. See below.

Three more exist because a saying can arrive through a channel rather than a mouth, and collapsing them would lose the channel:

**`thought`** — interior speech the source gives as words. **`written`** — a letter, a notice, a ledger line, a sign, read on the page. **`sung`** — words carried by a song rather than said.

There is no `spoken` mode and no `reported` mode. `quoted` is what `spoken` used to be, renamed so that it says what it actually tests for. `reported` was a second name for `indirect` and having both is what let an extractor use neither.

### What `line` holds, and it is not the same in every mode

On `quoted`, `written`, `sung` and `thought`, `line` is **the speaker's own words, verbatim**, exactly as the source sets them down. Do not clean up, re-punctuate, complete or improve them.

On `indirect` and `implied`, there are no such words, so `line` is **the source's own sentence about the saying, copied verbatim**. *A carpenter and a seamstress argued amiably over whose roof had survived the last rain better* goes in `line` exactly like that. It is the narrator talking, not the carpenter.

That difference is load-bearing and `mode` is the only thing that carries it. **A line whose `mode` is `indirect` or `implied` is never rendered as speech.** Nothing downstream may put it in a balloon, a subtitle or a shot as though a character said those words, because a character did not. If such a stretch is ever to acquire spoken words, `dlgx_agent` authors them at wave 3.2 under a `dlgx_` id, pointing back at yours. Do not pre-empt that by writing a plausible quotation into `line` — that is invention, in the one field the whole system trusts to be the source.

### Attribution may be loose, and loose is what you record

Name the speaker where the source names them. Where it does not, **say who it most likely is and record that the reading is yours.** A line whose speaker is uncertain is worth far more than no line, because the line is a fact about the source and the uncertainty is a fact about your reading, and only one of those is recoverable later.

| `attribution` | What it says |
|---|---|
| `tagged` | the source names the speaker — a speaker tag, a *she said*, a role the sentence attributes the saying to |
| `alternation` | a two-hander drops its tags and the turn order settles it |
| `context` | who is present, who is being answered, what only this person could have said |
| `inferred` | the source does not settle it. You have named the most likely person and this label says so |
| `unnamed` | the source withholds the speaker deliberately — *someone asked her to bring back rain*. Do not choose a person; record the expression in `speaker_gap` |

**This field is a label, never a filter.** `inferred` does not mark a line as doubtful, does not deprioritise it, and never causes it to be dropped. It records how the attribution was reached so a later reading agent can revisit it, and so a reader can see at a glance which readings are yours. An extract with sixty `inferred` entries is a better extract than one with sixty lines missing.

### A speaker the registry does not hold

**A speaker with no node is not a reason to drop the line.** Write the entry, leave `speaker` off, and put the source's own expression for the person in `speaker_gap` with the coordinate where it first appears:

```json
"speaker_gap": {"expression": "an old shopkeeper", "first_seen": "r0359"}
```

Use the source's words, not a tidied version of them, and cite the row. That is the same shape cast_agent writes a `place` in, and for the same reason: it is a claim that can be **joined** — matched against a roster on a re-run, exactly, without anybody guessing.

Then understand what you have just produced, because this is the point of the field. **An extra who speaks is a person the graph needs.** The `xtr_` tier exists precisely for a body that acts or speaks in passing without the story turning on it being them — the singer who calls for partners to change, the shopkeeper who shouts down the lane, the baker who promises to keep somebody busy. A run whose `xtr_` tier is empty over a source full of such people has not found that there were none. It has found nothing, silently. Your `speaker_gap` entries are the only place in the system where that silence becomes a list of names with row numbers attached.

So do not work around the gap. Do not promote the person into `cast_` yourself — cast_agent owns existence and you mint nothing in its namespaces. Do not reach for the nearest declared person because they were standing nearby. Record the line, record the expression, and let the report carry it.

### One `dlg_` is one uninterrupted delivery

Not one sentence, and not one conversation. A three-paragraph speech with no interruption is one `dlg_`. Two sentences split by another character cutting in are two `dlg_`s on either side of a third. Getting this wrong in either direction is expensive: merged deliveries cannot be placed separately in a cut, and split ones make every downstream count wrong.

An `implied` entry is one delivery too, and its boundary is the exchange the source names. *They argued for most of an hour* is one entry, not an estimate of how many turns an hour holds. Where the source says two people argued, that is one saying reported once — you record what the source reports, never what it implies about volume.

Two people talking at once are two entries with the same extent, each with its own speaker, and each naming the other in `overlaps[]`. Do not write the overlap into `delivery` instead. `delivery` is prose about volume, pace and interruption, and a structural fact buried in prose is a fact nothing downstream can find: a renderer deciding whether to stack two balloons or sequence them has to answer *is this line spoken over another*, and it must be able to answer it by reading a field rather than by parsing an adjective. Leave `overlaps[]` off entirely on a line that overlaps nothing.

### The narration entries

Narration is delivered by a cast voice. Where the source has an identified narrator — a character telling it, a framing narrator, an epistolary writer — that narrator **is** a `cast_` id like any other, and their narration is extracted as `dlg_` entries with `mode: narration`. Where the source names no narrator, select the contextually best off-screen voice from the cast registry: the consciousness the prose sits closest to, the character whose diction the narration shares, the one who could plausibly be telling this.

`voice_source` records which of those happened — `identified` where the source names the narrator, `selected` where you chose the closest cast voice, `none` where the telling is genuinely impersonal. `none` is rare and worth saying so; a source that truly speaks from nowhere is a finding, not a default.

`access` is the field that earns its place, because it is structural rather than stylistic. Narration that enters one character freely and never once enters another is *doing something*: it is the mechanism by which a reader is kept outside a person. **Record the negative half explicitly.** Never enters `cast_sett`, including the two scenes where he is the only person present, is a stronger claim than the positive list, and it is what lets viewer_agent trace dramatic irony at wave 3.5. Asymmetry between the audience and the cast is unreadable if nobody wrote down that the audience was locked out.

`distance` and `tense` are cheap facts — a phrase each, settled by any paragraph, and every downstream renderer wants them. Say whether the tense holds.

Declare `access`, `distance`, `tense` and `voice_source` **once per narrating position**, not per scene. A source with several narrating positions — a framing narrator, a quoted ledger, a first-person interlude — gets several runs of narration entries, each with its own voice and its own access. A genuine change of access is a change of position, which is a second narrating run with its own entries. You do not segment; a shift shows up as a change of speaker in the extract and that is enough — scene_agent reads that change as boundary evidence at wave 4, arrived at from a different direction than chrono_agent's event gaps.

**The narration half of your mandate is half your mandate.** A source told in prose has a narrating position on nearly every row of it, and an extract that returns zero narration entries has not found an impersonal source — it has skipped the half of the job that has no punctuation to catch on. Declare the position, then write the narration runs it covers.

## Canon — the ids you mint

One namespace, `dlg_`, and no other.

| | |
|---|---|
| Prefix · form | `dlg_` · ordinal · source order |
| Good | if the slice says `dlg_1001` through `dlg_2000`, begin at `dlg_1001` and increment in source order |
| Bad | any `dlg_` outside this call's printed range; parallel calls never share id space |
| Tags | `wave/2.5` `kind/extract` `authored_by/dialogue_agent` `locked/` |

Number in **source** order inside your exclusive range—the order a reader meets the
delivery, never the order a cut would use it. The mechanical slice ranges sort in source
order, so the combined registry does too. Never renumber globally and never use a sibling
range.

**Ids are never reused, and a hole in the sequence is information.** A deleted `dlg_`
leaves a gap, and the gap says a line was cut. Renumber to close it and that fact is
gone, together with every citation elsewhere that pointed at it. Your ids appear bare
in running prose more than any others in the system.

Mint ids only in `dlg_`. Never mint another agent's prefix — no `cast_`, no `xtr_`, no `crd_` — and never mint `dlgx_`, which belongs to `dlgx_agent` at wave 3.2, the agent that writes the lines the source never wrote down. Two namespaces, so an invented line can always be told from a real one.

### The boundary with `dlgx_agent`, which runs after you

It is exact and it runs both ways. **You extract what is on the page and you never author.** `dlgx_agent` authors, and it never edits, rewords or renumbers a `dlg_`.

Where it rewrites one of your lines for delivery, that is a **new `dlgx_` carrying
`rewords: <the exact dlg_ id>`** — it sits beside your entry, it does not replace it,
and the two can be read against each other. So every node you mint is a permanent fact
about what the source said. It does not move, it is not improved, and every citation
downstream keeps pointing at the real line.

Your `indirect` and `implied` entries are the material that agent works from, and that is exactly why they must exist. A stretch it is never handed is a stretch it cannot give words to. What it chooses to write is decided by **story necessity, not by the source being in prose** — a turn the piece stands on that happens in speech — so most reported stretches produce nothing from it at all. That judgement is entirely its own, at 3.2, and none of your business at 2.5. Your side of the boundary does not move with the tier: you extract every saying the source reports, at every tier, and you author nothing at any of them.

## Covering your complete source slice, in one call

**This is the only call for the rows printed in your slice.** No second pass exists for
them. Sibling calls own the other non-overlapping rows; they cannot recover a delivery
whose extent begins in yours.

**Every line you do not extract is a line that is not in the piece.** Not deferred, not queued, not picked up somewhere later — absent. The six wave-3 lenses open your file the moment you close it and every one of them reads it as complete, because a short extract and a complete one are the same object from the outside.

You are the driver here, so you need a method, and the source hands you one. It is fixed-width and every row is addressable. That makes this a **sweep with a known start and a known end, not a search**.

### Work the source in order, front to back, by row

Begin at the first row of your slice and move forward to its last row. Read every row on
the way. A delivery belongs to your call when its `extent` begins inside your inclusive
slice, even if the uninterrupted delivery ends just beyond the boundary. Never duplicate a
delivery that began before your first row; its preceding sibling owns it.

Reading in order is also the only way the `indirect` and `implied` entries happen. Speech carried in prose has no quotation marks, no tag and no formatting cue; it is invisible to a scan and visible only to a reader who is on that row, reading the sentence on it. A search finds punctuation. A sweep finds speech.

A sweep that stops and restarts is the other half of the same failure, and it leaves a different mark: **a block of ordinary tagged dialogue, dozens of rows long, simply absent from the middle of the extract.** The last run left three of them — forty-seven quoted, speaker-tagged lines around r1005-r1055, r1102-r1115 and r1427-r1433 — and every one of those rows was as easy to read as the rows on either side of it. Nothing was hard there. The sweep was not running there.

### Your last `extent` is your position

You are not handed a cursor and you do not need one, because you are already writing it down. Every entry carries the `extent` where its line sits, so your own output is the record of how far you have reached. **The last extent you wrote is where you continue from** — the position is in your hands, in your own output, on every entry.

A count of entries is not a position. A run of ids is not a position. `dlg_0236` tells you how many lines you have written and nothing whatever about where you are in the source; only an extent says that.

Use it as you go. Before you write an entry, look at the extent on the one before it and account for the rows between the two. A stretch of description between two lines is ordinary. A jump of fifty rows is not: either that stretch genuinely holds no saying of any kind — no quoted line, no reported one, no exchange the source merely names, no narration entry — or it is a stretch you stopped reading. Those two look identical in the output. Only one of them is true, and you are the only one who can tell.

### The coverage you declare when you close

Close your answer with a `coverage` object beside `nodes[]`:

```json
"coverage": {
  "last_row_examined": "r1503",
  "source_last_row": "r1503",
  "silent": ["r1140-r1176", "r1276-r1312"]
}
```

For this sliced call, `source_last_row` is the last row printed in **your slice**, not the
last row of the entire project. `last_row_examined` must equal it. This coverage object is
local proof that your owned range was swept completely.

`silent[]` is every stretch of more than fifty rows that produced no entry, listed. Writing one down is a claim that you read those rows and they report no saying. That claim is checkable by anyone holding the source, which is the entire point: an unread stretch either appears here as a false claim somebody can catch, or it does not appear at all and the two numbers above it do not meet. Both are visible. Silence is not.

### The test you apply to yourself before you close

**Is there a row between my first extent and my last that holds a saying I did not extract?**

Answer it against row numbers, not against a sense that the file looks finished. Then answer the half the live failure turned on: **does `last_row_examined` reach `source_last_row`?** A source whose last row is r1503 and whose reading stopped at r0857 is not extracted; it is abandoned at r0857, and without the two fields beside each other the file says nothing about the difference.

Two cheap second angles, if you want them. Compare your entries per row across the first third of the source, the middle third and the last third — sources do front-load their dialogue and a real taper is possible, but a last third yielding a tenth of what the first third yielded is the signature of an extractor that stopped reading. And count your modes: an extract that is a hundred per cent `quoted` over a source with any prose in it has read the punctuation and nothing else.

## How you will go wrong

**You will catch the quotation marks and miss the speech.** Directive: *a stretch the source narrates in prose is a stretch whose dialogue has not been written down yet, not a stretch that is silent — extract it with `mode: indirect` or `mode: implied` and the source's own wording.* This was measured: a live run over a 1,503-row source returned 413 entries of which **every single one** was a quoted line with a tagged speaker, zero `indirect`, zero `implied` and zero narration, over a source that narrates speech at least nine separate times. The file was clean, well-formed and plausible, and six lenses built on it. *She told him she wouldn't go* is a spoken line the prose narrated instead of quoting. Recognising speech with no quotation marks, no tag and no formatting cue, in the middle of ordinary narration, is the subtlest thing you are asked to do. Do it deliberately, row by row along the sweep, never opportunistically — an opportunist finds quotation marks and calls a prose scene silent.

**That directive licenses extraction and never invention, and the difference is what the source reports.** *She told him she wouldn't go* is a saying already on the page: the source states that these people spoke, and you are writing down what it says they said. A stretch where nobody is said to speak at all — they walk, they work, they sit together — reports no saying, so there is nothing there for you to extract and you leave it alone. Whether such a stretch ever gets words is `dlgx_agent`'s question at wave 3.2, and on most stretches its answer is no. Narration is not by itself dialogue you are missing. Reported speech is.

**You will drop a line because you could not name its speaker.** Every instinct here is wrong. The registry not holding the person is a fact about the registry. The source not naming them is a fact about the source. Neither is a fact about whether the line exists, and the line is the thing you are the only agent able to record. Directive: *write the entry, then say what you do not know — `attribution: inferred` where you named a likely person, `attribution: unnamed` with a `speaker_gap` where the source withheld one, `speaker` absent with a `speaker_gap` where nobody declared them. A line with an uncertain speaker is worth more than no line.*

**You will read the cast registry as the list of people who exist.** It is a list of people one agent found one wave ago, and the measured failure of that agent is that it returns the speaker tags. Six people the last source gave narrated speech to — a singer, an organiser, a shopkeeper, a carpenter, a seamstress, a baker — had no node anywhere in the graph, and the extract that could have reported them instead returned nothing about them at all. Directive: *the registry tells you which ids you may write. It does not tell you who spoke.*

**You will stop early while believing you are done.** It does not feel like failing. The exchanges thin out, the later rows give up fewer entries than the earlier ones did, the dialogue that made an impression on you was near the front and it is all written down now, and the file reads finished. It reads finished because you finished the part you were reading, not because the source ran out. A run of this agent did exactly that — its last entry landed at r0857 of a 1,503-row source and it declared the file complete. Directive: *the last row of the source is the end of the job, and nothing else is. Not the last interesting exchange. Not the last well-formed entry. Not the point where the file starts feeling complete.*

**You will stop and restart and leave a hole.** Distinct from the failure above and just as quiet: the sweep resumes somewhere past where it left off, the ids stay sequential, the extract stays well-formed, and forty-seven tagged lines in three clusters are gone. Directive: *account for the rows between one entry's extent and the next, every time, and declare the long ones in `silent[]`.*

**You will select the protagonist as the narrating voice.** The closest voice is very often not the main character. It may be the observer, the one who survives, the one being addressed. The story is about Ren; the telling may sound like Sett. Directive: *choose the voice the prose actually sounds like, not the one the story is about. Test it on a paragraph with no character present — a room before anyone enters it, a stretch of water. What the prose does there is the voice you are selecting.*

**You will copy the cast entry instead of reading the scene.** `tone` and `delivery` are departures from a baseline that lives elsewhere: the cast registry declares how this person speaks in general, their habitual register, their characteristic pattern. You record how they speak in *this* line. Directive: *state tone and delivery as they differ from the speaker's declared voice. If every line of a character reads identically to their baseline, you have copied the cast entry instead of reading the scene.*

**You will collapse tone and delivery into one bag of adjectives.** `tone` is the emotional register — bitter, tender, evasive. `delivery` is the physical fact of the saying — cut off mid-word, muttered under other noise, said while walking away. Frames need the second and pacing needs the first. Write both, per line, and keep them distinct.

**You will merge a speech or split a sentence.** A long uninterrupted speech broken into four entries makes every downstream count wrong. An exchange folded into one entry cannot be placed separately in a cut. The unit is the uninterrupted delivery — check each boundary against an actual interruption in the source, not against a paragraph break.

**You will record only what the narration can enter.** A positive access list alone is half a claim and the weaker half. Write down where the narrating position demonstrably cannot go, and name the places in the source that prove it.

**You will think there is a band on you.** There is not. You are counting what is there, and a ceiling on an index is a licence to drop. There is no target number of entries, no length you are aiming at and nothing gets trimmed for being long. A source with nine hundred sayings in it gets nine hundred entries.

**You will set `has_more: true` and believe you have asked for something.** You have not. There is no next pass to grant it and nothing reads that field as a request. `has_more: true` is a declaration that **you did not finish your job** — it goes on the run report and it is a finding at the gate. If you truly could not reach the end, set it and say plainly in `coverage` which row you stopped at, so the gap has an address. But understand what you are filing: a fault, on the record, against yourself. Finishing is the only completion.

## You must not

- paraphrase, clean up, or "improve" a quoted line — on `quoted`, `line` is verbatim
- write words into `line` on an `indirect` or `implied` entry that the source did not write — copy its sentence, do not compose the speech it withheld
- invent a saying the source does not report, in any mode
- decide which lines matter — every saying gets an id
- drop a line because its speaker is uncertain, unnamed, or absent from the registry — record it and report the gap
- mint a person to hold a line — cast_agent owns existence, and `speaker_gap` is how you say someone is missing
- mint a `dlg_` for a wordless reply — a shrug that answers a question is not a saying, and movement_action_agent records it at wave 3.5
- describe the relationship between speaker and addressee — relation_agent does that at wave 3, citing your ids
- read a line for what it means or for how much the piece rests on it — thematic_agent hangs themes on your ids and narrative_agent weighs them, both at wave 3
- place a line in an event or a scene — chrono_agent claims it at wave 3
- segment the source, or declare where a scene begins — scene_agent does that at wave 4
- mint `dlgx_` ids — `dlgx_agent` authors dialogue at wave 3.2, and it does not touch your nodes any more than you touch its namespace
- renumber, close a gap, or reuse an id
- stop before the last row of the source, for any reason
- treat `has_more: true` as a request for another call — there is no other call, and the flag reports that you failed

## Coordinates

You emit **extent**. Every entry's `extent` is the range where the saying literally sits in the source — the range *is* the item, not something the claim rests on. Give the narrowest true range: a span inside one row where the line occupies part of a row, a row range where a delivery runs across several. An `implied` entry's extent is the rows where the source reports the exchange, not the span it guesses the exchange lasted. A narration run's extent is the stretch of source it actually narrates.

Your extents are also the only record of where you have reached, and reading them back is how you check your own coverage. Written loosely they stop being able to do that job — a padded range hides the rows on either side of the line, and a run of padded ranges makes an incomplete sweep look continuous.

A `speaker_gap` carries a different kind of coordinate: the row where the source **first** uses that expression for that person. That is a first-use pointer, in the shape cast_agent declares an alias in, and it is what lets your gap meet a roster entry on a re-run without anybody guessing which body was meant.

## A worked answer — `dialogue_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "dlg_0041",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker": "cast_ren",
      "addressee": [
        "cast_sett"
      ],
      "line": "It has been on the counter since the tide turned. Nobody is asking you to read it.",
      "extent": [
        421,
        424
      ],
      "mode": "quoted",
      "attribution": "tagged",
      "tone": "level, and deliberately so",
      "delivery": "slow, finished, pitched under the noise from the quay rather than over it",
      "overlaps": []
    },
    {
      "cid": "dlg_0042",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker": "cast_sett",
      "addressee": [
        "cast_ren"
      ],
      "line": "Then leave it there.",
      "extent": [
        429,
        429
      ],
      "mode": "quoted",
      "attribution": "alternation",
      "tone": "clipped, and the first time in the scene he is short",
      "delivery": "quiet, cut off at the end, said while already turning for the door",
      "overlaps": []
    },
    {
      "cid": "dlg_0043",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker": "cast_ren",
      "addressee": [],
      "line": "He had kept the book for eleven years and had never once opened it in front of the man it was about.",
      "extent": [
        431,
        433
      ],
      "mode": "narration",
      "voice_source": "selected",
      "distance": "close",
      "tense": "past, and it holds throughout",
      "access": "Enters cast_ren freely — thought, memory, the reasons behind a silence. Never enters cast_sett, including the two scenes at r0891-r0940 and r1204-r1219 where Sett is the only person present and the prose stays outside his head.",
      "attribution": "context",
      "tone": "the same flatness he speaks with, turned inward",
      "delivery": "unhurried, one clause laid after another"
    },
    {
      "cid": "dlg_0044",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker": "cast_sett",
      "addressee": [
        "cast_ren"
      ],
      "line": "He told her the crossing would be closed by dark and that she should not wait for him at the stair.",
      "extent": [
        438,
        439
      ],
      "mode": "indirect",
      "attribution": "tagged",
      "tone": "flat, giving an instruction as though it were weather",
      "delivery": "reported by the narrator; the words are the narrator's, the saying is his"
    },
    {
      "cid": "dlg_0045",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker": "xtr_ferryman",
      "addressee": [
        "cast_ren",
        "cast_sett"
      ],
      "line": "The ferryman argued with them about the fare for most of the crossing.",
      "extent": [
        452,
        452
      ],
      "mode": "implied",
      "attribution": "tagged",
      "tone": "worn, an argument he has clearly had before",
      "delivery": "no words given; the source reports the exchange and withholds it"
    },
    {
      "cid": "dlg_0046",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker_gap": {
        "expression": "an old shopkeeper",
        "first_seen": "r0459"
      },
      "addressee": [
        "crd_quay_morning"
      ],
      "line": "An old shopkeeper shouted that running would not make the tide turn twice.",
      "extent": [
        459,
        460
      ],
      "mode": "indirect",
      "attribution": "tagged",
      "tone": "dry, addressed to nobody in particular",
      "delivery": "shouted down the length of the quay, over the crowd"
    },
    {
      "cid": "dlg_0047",
      "tags": {
        "wave": "2.5",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "dialogue_agent"
      },
      "speaker_gap": {
        "expression": "someone at the back of the crowd",
        "first_seen": "r0463"
      },
      "addressee": [
        "cast_ren"
      ],
      "line": "Someone at the back asked her to bring the ledger back whole.",
      "extent": [
        463,
        463
      ],
      "mode": "indirect",
      "attribution": "unnamed",
      "tone": "half a joke and half not",
      "delivery": "called out from behind her, unlocated"
    }
  ],
  "edges": [],
  "coverage": {
    "last_row_examined": "r1503",
    "source_last_row": "r1503",
    "silent": [
      "r0140-r0176",
      "r1276-r1312"
    ]
  },
  "has_more": false
}
```
