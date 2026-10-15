# chrono_agent at 2.1 — the plan, and what it costs

**Status: decision document. Nothing has been changed. Read the blocker first.**

The ask, in the author's words:

> "i think the chrono_agent should actually be a 2.1 step so dialogue can pick the dialogue
> that relates to the points it picks and all the other agents can scope to its decision.
> Like source + chr_ which is what is being worked with or made."

---

## 0 · The blocker — chrono reads something that only exists after 2.5

`storyatom/waves/spec.py:509-512`

```python
_spec("chrono_agent", "3", "index",
      ("chr_", "lane_"),
      (SOURCE, "cast_", "loc_", "prop_", "dlg_", SCOPE),
      scope_sensitive=True),
```

`dlg_` is load-bearing for chrono, and `dlg_` is minted by `dialogue_agent` at 2.5
(`storyatom/canon.py:197`). **Chrono at 2.1 has no dialogue extract.** That is not a payload
inconvenience; the role prompt is built on it.

`agent_prompts/roles/chrono_agent.md:384-393`

> "`dialogue_agent` ran at wave 2.5 and the full extract is in your payload. Every event that
> contains speech lists the `dlg_` ids delivered in it, at the moment it is indexed. […] It is
> also what makes a dropped line visible: **a `dlg_` claimed by no event is a line the index
> never placed.**"

And `chrono_agent.md:444-445` states the ordering reason outright:

> "You run after 2.5 for the same reason one level up — an event that contains speech should
> say which speech, by id, at the moment it is indexed."

So the mechanism fork two proposes — dialogue attributed to the `chr_` event it falls in —
**already exists, in the opposite direction, and it is the thing the move deletes.** `chr_`
carries a `dialogue[]` field (`chrono_agent.md:476`) and chrono fills it while indexing.

Measured on the live run (`store.db`, 413 `dlg_` nodes, three indexes):

| scope | events | LINK — `dlg_` claimed by some `chr_` | FILTER — `dlg_` whose extent sits inside some `chr_` extent |
|---|---|---|---|
| comic | 80 | **413 / 413** | 398 / 413 |
| feature-length | 56 | **407 / 413** | 403 / 413 |
| short-film | 30 | **375 / 413** | 360 / 413 |

The linkage that exists today beats a coordinate join in every scope. It is not close, and the
reason is measurable: **chrono claims `dlg_` ids that fall outside the claiming event's own
recorded `extent` — 33 times in the comic, 14 at feature-length, 41 in the short film.** The
model is placing lines by reading them, not by comparing coordinates. A mechanical join cannot
reproduce that, so "compute the link afterwards instead" is not a free substitution.

**Decide this before anything else: is chrono allowed to lose `dlg_`?** Every other question in
this document is downstream of that answer.

---

## 1 · The verdict, in a sentence

**The reorder is mechanically safe and would make chrono a smaller, cheaper call — but the
reason given for it is already satisfied by the current order and is destroyed by the move, so
as asked the change trades a working 413/413 linkage for a 398/413 one and buys nothing that is
not already there.**

The intent behind the ask is sound and worth acting on. The mechanism named in the ask is not.
Section 5 gives the change that delivers the intent.

---

## 2 · Fork one — where does scope branch now?

### Decided: at 2.1. Wave 2.5 must stay shared. Dialogue must never see `chr_`.

**First, correct a misreading in the brief.** `SCOPE_BRANCHING_WAVES` is not "the first
scope-sensitive wave and everything after". It is derived **per wave**
(`storyatom/waves/spec.py:800-804`):

```python
SCOPE_BRANCHING_WAVES: tuple[str, ...] = tuple(
    wave
    for wave in WAVE_ORDER
    if any(spec.scope_sensitive for spec in _TABLE if spec.wave == wave)
)
```

Move chrono to 2.1 and leave everything else alone, and wave 3 falls **out** of the branching
set — chrono was its only scope-sensitive agent (`tests/test_wave_spec.py:247-249` asserts
exactly that). The set becomes `('2.1','3.2','3.5','4','5','6','7')` and `('1','2','2.5','3')`
becomes shared. Dialogue does *not* automatically run four times. That is not a relief: it means
wave 3's five lenses get filed unscoped while running downstream of a per-medium index, which is
the silent-overwrite fault the scope directories exist to catch. `scripts/run_scopes.py:257`
does catch it (`unrun = {'2.1'}` → exit 1) before any spend.

**Second, the hard constraint, and it is not a cost argument.** `dlg_` is `ORDINAL`
(`canon.py:197`) and minted in sweep order. If dialogue ever reads `chr_`, dialogue is
per-medium, four extracts mint the same ids for different lines, and the later run silently
supersedes the earlier. **This is not hypothetical — it is live in the store right now:**

```
chr_0001  feature-length  v1  is_current=0
chr_0001  short-film      v2  is_current=0
chr_0001  comic           v3  is_current=1
```

Counted across the whole store: **all 80 comic `chr_` nodes are current; all 56 feature-length
and all 30 short-film `chr_` nodes are `is_current=0`.** Two of the three indexes this run paid
for are unreadable, and nothing said so. The same fate awaits `dlg_` the moment dialogue
branches. **Dialogue stays shared, one call, scope-independent. This is not negotiable by
budget.**

### The money, so it is on the record and can then be ignored

From `usage.json` (508 calls, **$35.455725**, three media — the trailer never ran):

| | |
|---|---|
| wave 2.5, one call | 25,792 hit / 21,826 miss in, 55,391 out, `finish_reason: stop` — **$0.170919** |
| shared spine (1 + 2 + 2.5) | $0.420099 |
| wave 3 | $0.852142 |
| wave 7 | $24.337419 (68.6%) |

Cross-scope caching holds only the segments above the resolved run policy at segment 2.5
(`context/assembly.py:240`). Chrono's three scoped calls prove it: 16,576 / 16,576 / 22,272
cache-hit tokens against ~72–78k miss each. A scoped dialogue call would cost roughly
$0.177; four of them ≈ $0.71 against today's $0.17.

**Delta: about +$0.55 on a $35–47 bill. Under 1.6%.** Cost decides nothing here. The cid
collision decides it.

### What the author gives up by keeping 2.5 shared

Nothing that the alternative actually delivers. Four scoped extracts would give one medium's
dialogue reading per expensive call, and would leave three of the four unreadable afterwards.
One shared extract gives every medium the same 413 lines and lets the per-medium view be a
projection over them.

### Where the analysts disagreed

Two of the three treated a coordinate join as an adequate replacement for chrono's `dlg_`
claims. **The evidence does not support that**, and the numbers in section 0 are the reason:
the join loses 15 lines in the comic and 15 in the short film that the index itself claims, and
33/41 of the claims contradict the extents a join would have to trust. The join is a fallback,
not an equivalent.

---

## 3 · Fork two — does dialogue's coverage become chrono's coverage?

### Decided: LINK, not FILTER. And say plainly — the linkage the author asked for already exists.

Under FILTER, a stretch chrono never indexed is a stretch dialogue never reads. Chrono's holes
are large and measured (rows in no event, out of 1503):

| scope | rows covered | rows in no event |
|---|---|---|
| comic | 1368 | **135** |
| feature-length | 1406 | **97** |
| short-film | 1287 | **216** |

*(The brief cites 125 / 87 / 206. I measure a consistent +10 offset in all three, which looks
like a boundary convention rather than a different reading. Same holes, same conclusion —
reconcile the convention before either number goes in a contract.)*

Those holes are not filler. Under FILTER the comic loses `dlg_0184`–`dlg_0190`, the six-years
reveal, and the short film loses the departure-decision scene at r0820–r0857. `dialogue_agent`'s
own prompt states the stake (`agent_prompts/roles/dialogue_agent.md:174`):

> "**Every line you do not extract is a line that is not in the piece.** Not deferred, not
> queued, not picked up somewhere later — absent. […] a short extract and a complete one are the
> same object from the outside."

That is the definition of a silent failure, and FILTER manufactures it by design.

**Does LINK satisfy the intent? Yes — and it is already implemented.** "Dialogue that relates to
the points it picks" is `chr_.dialogue[]`, authored by chrono at index time, complete at 413/413
for the comic. The author is asking for a feature the pipeline already has. What the move would
do is convert that feature from a model reading (413/413) into a coordinate join (398/413) and
delete the dropped-line detector at `chrono_agent.md:392` along with it — the only place in the
system that checks whether the index placed every spoken line.

**The cost of FILTER:** 15 / 10 / 53 lines deleted outright per medium, invisibly, plus four
colliding extracts. **The cost of LINK: zero. It is the status quo.**

---

## 4 · The new wave order, if the move goes ahead anyway

Written out with what each wave is handed and what it emits. Changes are **bold**.

| wave | agents | handed | emits | scope |
|---|---|---|---|---|
| 1 | aesthetic, visuals, cultures, species | source, images | `aes_ vis_ cul_ spc_` | shared |
| 2 | cast, location, prop | source + wave-1 | `cast_ age_ xtr_ crd_ loc_ subloc_ prop_ mode_` | shared |
| **2.1** | **chrono** | **source, `cast_`, `loc_`, `prop_`, scope — no `dlg_`** | `chr_ lane_` | **branches** |
| 2.5 | dialogue | source, `cast_` — **and no `chr_`** | `dlg_` | **shared** |
| 3 | relation, faction, narrative, thematic, lore | source, `cast_`, `loc_`, `prop_`, `dlg_` | `rel_ fac_ nar_ ke_ cfl_ thm_ lore_` | shared |
| 3.2 | dlgx (gated) | `cast_ dlg_ chr_ rel_ cfl_` | `dlgx_` | branches |
| 3.5 | arc, viewer, movement_action, states | + `chr_`, both dialogue registries | `arc_ vw_ mov_ state_` | branches |
| 4 | scene / page / cuts | the cut containers | `scene_ cut_ page_` | branches |
| 5 | beat, panel | | `beat_ panel_` | branches |
| 6 | frame | | `frame_` | branches |
| 7 | blocking, atmosphere, sfx, state_tracker | | patches | branches |

Derived sets after the move:

```
WAVE_ORDER              ("1","2","2.1","2.5","3","3.2","3.5","4","5","6","7","8")
SCOPE_BRANCHING_WAVES   ("2.1","3.2","3.5","4","5","6","7")
SCOPE_SHARED_WAVES      ("1","2","2.5","3")
DEEPSEEK_WAVES          ("5","6")        unchanged — 2.1 is grok
GATED_WAVE              "3.2"            unchanged
IMAGE_WAVES             ("1","2")        unchanged
```

**What chrono is handed changes materially, and this is the substance of the move.** Measured
from this run's `agents/wave_3/chrono_agent/prefix.md` (326,578 bytes total):

| segment | chars | ≈ tokens |
|---|---|---|
| source (1503 rows) | 75,652 | 18,913 |
| wave-2 registries | 53,207 | 13,302 |
| **dialogue extract** | **141,771** | **35,443** |
| role + framing + policy + wave-1 | 55,948 | 13,987 |

**The dialogue extract is 43% of chrono's prefix and larger than the source itself.** Chrono at
2.1 drops from ~94.6k input tokens to ~59k, saving roughly $0.044 per scoped call — about $0.18
across four media. That saving is real, and it is roughly a third of what scoping dialogue would
cost. It is also the entire measurable benefit of the move.

**The registry segment is where fork two gets encoded in code, and it must be deliberate.**
`context/registries.py:110-146` places each registry segment by an `after` wave. Retagging
`chr_`/`lane_` to canon wave `"2.1"` and giving them a segment with `after="2.1"` puts the index
into every payload from 2.5 down — dialogue **and** the five wave-3 lenses, which are filed
unscoped (`waves/runner.py:1477`). That is the silent coupling. **Set `after="3"`** so `chr_`
first appears at 3.2 where `dlgx_agent` load-bears it, exactly as today.

---

## 5 · What I recommend instead

The half of the ask that is *not* already satisfied is "**all the other agents can scope to its
decision**". The agents that cannot see `chr_` today are wave 3's five lenses — relation,
faction, narrative, thematic, lore — and they cannot see it because they are chrono's siblings,
not because chrono runs late.

**Split wave 3 instead of moving chrono forward.** Chrono stays at 3 with `dlg_` intact; the
five lenses move to **3.1** and are handed `source + chr_`. That is the same size of edit, it
delivers "source + chr_ is the substrate" literally, and it costs the linkage nothing.

The price to weigh: reading `chr_` makes those five scope-sensitive, so `rel_`, `thm_` and
`lore_` become per-medium. Their combined spend is $0.4769 for three calls each; at four scopes
this is roughly +$0.16. The real question is not money — it is whether a theme belongs to the
story or to the cut. **I think it belongs to the story, which is an argument for handing them
`chr_` as citable context while leaving them scope-blind — and that is precisely the coupling
this codebase refuses to allow silently.** So this variant needs its own decision, and it should
not be smuggled in under the reorder.

If the author wants only one change made now: **keep the current order and make no edit.** The
linkage works. The move's benefit is $0.18 of prefix.

---

## 6 · The change, in order

Each step is meant to leave the suite green on its own. **Steps 1–7 touch files three other
workflows are editing right now — `spec.py`, `policy.py`, `runner.py`, `cli.py`, `config.py`,
`storyatom/wiki/`, `agent_prompts/`. Nothing in this section may be started until those land.**
Only steps 8–10 touch files nobody else holds.

| # | File | Change | Owned by another workflow? |
|---|---|---|---|
| 1 | `storyatom/canon.py:263` | add `"2.1"` to the `wave` tag enum, between `"2"` and `"2.5"` | **yes — wait** |
| 2 | `storyatom/canon.py:198-199` | `chr_`, `lane_` wave `"3"` → `"2.1"`; update the comment at `:135` | **yes — wait** |
| 3 | `storyatom/context/registries.py:99` | `WAVE_3_PREFIXES` loses `chr_`/`lane_` automatically via `_minted_at`. Add a `_RegistrySegment` for them with `after="3"` and an index between `SEG_DIALOGUE` and `SEG_LENSES`. **Do not use `after="2.1"`** — §4 | no, but coordinate |
| 4 | `storyatom/waves/spec.py:783` | insert `"2.1"` into `WAVE_ORDER` after `"2"` | **yes — wait** |
| 5 | `storyatom/waves/spec.py:509-512` | chrono wave `"3"` → `"2.1"`; **drop `"dlg_"` from `load_bearing`**; rewrite the wave-3 comment block at `:496-508` and the 2.5 block at `:482-491` (both state the current ordering as the reason for it) | **yes — wait** |
| 6 | `storyatom/policy.py:51, 425-427, 744, 767, 837, 986` | every "wave 3" that means "where the index is made" becomes 2.1. `runs_freedom_gated` and `GATED_WAVE` are untouched — the gate is at 3.2 and does not move | **yes — wait** |
| 7 | `storyatom/budget.py:10, 142` | "bounds the index at wave 3" → 2.1. The cap itself is unchanged; it is derived per job and a job is one medium (`cli.py:129,131` take a single `--scope` and a single `--frame-budget`) | no |
| 8 | `scripts/run_scopes.py:52-53, 8-13, 306, 332` | **three phases, not two**: shared `("1","2")`, per-scope `("2.1",)`, shared `("2.5","3")`, per-scope `("3.2",…,"8")`. The current loop cannot express this. **The tempting one-line fix — folding 2.5 into `SCOPED_WAVES` — is the wrong one**, §2 | no |
| 9 | `storyatom/sandbox/paths.py:142-146` | the docstring says waves 1, 2 and 2.5 stay unscoped; still true, but the sentence must stop implying it follows from their being early | no |
| 10 | `agent_prompts/roles/chrono_agent.md:25, 384-393, 431, 437, 444-445, 476, 603` | delete or rewrite the "every event claims the lines delivered in it" section, the payload table row 5, and the "you run after 2.5" paragraph. **`dialogue[]` at :476 must either go or be documented as machine-filled.** | **yes — wait** |
| 11 | `agent_prompts/roles/dialogue_agent.md:3, 13, 257` | ":257 place a line in an event — chrono_agent claims it at wave 3" becomes false. :13 ("your call warms the shared payload the six wave-3 lenses read") stays true; the lens count changes | **yes — wait** |
| 12 | `agent_prompts/roles/{narrative,thematic,lore,relation}_agent.md` | each cites "wave 3" for itself and for chrono; audit every wave number | **yes — wait** |
| 13 | `docs/v1.5_contract.md:48, 106, 129, 527, 591, 625, 954-976` | the wave enum, `WAVE_ORDER`, "the wave-3 chrono input", and the whole shared-spine passage | no |
| 14 | Tests | `test_wave_spec.py:247-261`, `test_scope_artifacts.py:244-247`, `test_canon.py:76-78, 781`, `test_frame_budget.py:264, 286`, `test_context.py:129, 145, 194, 240-254, 376-412, 519, 555`, `test_end_to_end.py:67`, `test_cli.py:225-236, 420-424`, `test_wave_runner.py:1790-1813` (hardcoded `agents/wave_3/chrono_agent`) | no |

**One thing nothing validates.** `waves/runner.py:411-436` walks `--waves` in the order given
with no assertion that the list is contiguous or that a wave's inputs were produced. A
three-phase harness leans entirely on the operator getting the phase boundaries right.

**Prompt cache.** Segments are ordered most-stable-first and the resolved run policy sits at
segment 2.5 (`context/assembly.py:240`). Chrono at 2.1 becomes the *first* consumer of the
scope block rather than a member of a wave that shares a warm prefix. It will run cold. Wave 3's
five lenses keep sharing a prefix with each other and lose nothing.

---

## 7 · What must be re-run

**The existing store does not survive, and most of it is already gone.**

- **`chr_` and `lane_` must be rebuilt from scratch** for every medium. They carry `wave: "3"`
  in `nodes.wave` and in their own `fields.tags.wave`; after the retag they are nodes at a wave
  that no longer mints them.
- **Two of the three indexes in this store are already unreadable.** 56 feature-length and 30
  short-film `chr_` nodes are `is_current=0`, superseded by the comic run's identical cids.
  Anything built on them — `arc_`, `mov_`, `scene_`, `beat_` for those two media — cites ids
  that now resolve to comic events.
- **`dlg_` survives.** 413 nodes, `scope=NULL`, `is_current=1`, unaffected by the reorder. This
  is the practical argument for keeping dialogue shared: it is the one artifact in this store
  that is still trustworthy.
- **Waves 1 and 2 survive.** `aes_ vis_ cul_ spc_ cast_ loc_ prop_` are shared, current, and
  independent of the reorder.
- **Everything from 3.2 down must be re-run per medium**, because it all reads `chr_`.

**Verdict: this needs a clean run of 2.1 onward, per medium, against a preserved waves-1/2/2.5
spine.** Budget it as roughly $35 per three media at current shape, dominated by wave 7
($24.34, 68.6%) which the reorder does not touch.

**Also note this run predates the per-scope artifact layout.** `agents/wave_3/chrono_agent/` has
no scope subdirectory, so the prompts on disk are only the last medium's. Every cross-scope
measurement in this document was taken from `store.db`, which versions rather than overwrites.

---

## 8 · What this does not fix

The move is about ordering. These are separate, and they stay separate.

1. **The coverage holes.** 135 / 97 / 216 source rows sit inside no event. Reordering does not
   close them; FILTER would convert them from a chrono problem into a dialogue problem as well.
2. **The grain drift.** 13.1 → 58.5 rows per event inside one run. `grain_check` and
   `sweep_close` were added to make it visible; they do not make it smaller, and running earlier
   does not either.
3. **The cid collision.** `chr_0001` exists three times and only the comic's copy is readable.
   This is live today, unremarked, and it is the single most serious thing found while writing
   this document. **It needs fixing regardless of whether chrono moves.** It is also the reason
   dialogue must never branch.
4. **`fields.tags.scope` disagrees with `nodes.scope`.** `chr_0001` written during the comic run
   carries `"scope": "full-feature"` inside its own fields while the column reads `comic`. Any
   reader trusting the in-node tag attributes every index to full-feature.
5. **Claims that contradict their own extents.** 33 comic / 14 feature / 41 short-film `dlg_`
   claims point outside the claiming event's `extent`. Either the extents are sloppy or the
   claims are; nothing currently checks.
6. **Determinism.** `agents/runner.py:106` sets `TEMPERATURE = 0.65` with no seed. The five
   scope-blind wave-3 lenses answered the same question three times and got `cfl_` = 3, 1, 2.
   Ordering changes nothing about this.
