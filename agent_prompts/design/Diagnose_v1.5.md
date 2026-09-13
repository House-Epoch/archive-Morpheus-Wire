> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [diagnose, the recording layer, storyatom check, the diagnostic]
tags: [type/plan, project/story-atom, area/architecture, status/built]
created: 2026-08-08
updated: 2026-08-08
status: built and run — 52 findings recorded over one live 508-call episode, 2026-08-08
---
# Diagnose v1.5 — the recording layer

The layer that reads what the agents **actually wrote**. Not a test, not a gate, not a judge: a recording instrument, whose product is a work list somebody can act on. 🔍

> [!abstract] Why it exists, in one sentence
> A live run over a real episode passed **496 unit tests while producing a graph two thirds destroyed** — 212 frames emitted and 70 surviving, zero `evt_` nodes, one agent's entire output silently rejected — and every one of those faults was a **shape** failure sitting in artifacts on disk that nobody was reading.

> [!tip] Where it sits
> [[Pipeline v1.5]] — the constraints and the wave diagram · [[Agent Roster v1.5]] — the contracts it reads output against · [[Canon and Naming v1.5]] — the id grammar it derives its checks from · [[Architecture v1.5]] — the store and the gates, which are a different mechanism for a different question

---

## The gap it fills

The test suite proves **the modules work**. Nothing in it proves **the agents write correctly**, and those are not the same claim — they are barely adjacent. A test asserts that `store.write_node` writes a node; it says nothing about whether `location_agent` minted an id inside the space its ask named, whether `viewer_agent` called its id field `cid` or `vw_id`, or whether the `dlgx_` a beat points at exists.

That second class of failure has three properties that make it worse than a crash:

- **It is silent.** Every call returned. Every call reported `problems: []`. The wave finished, the run finished, the package rendered.
- **It is upstream-shaped.** One bad namespace at wave 2 produces hundreds of dangling pointers at wave 6, and the wave-6 noise is what a reader sees first.
- **It is legible only in the artifacts.** The evidence was on disk the whole time, per call, in `sandboxes/<project>/agents/wave_<w>/<agent>/`. Nothing was opening it.

So the layer is not a new kind of correctness. It is the act of reading files that already existed.

## What it is for: tuning prompts

The loop this exists to serve is one loop and everything below is in service of it:

> **run → read the record → edit a role prompt → run again → compare.**

Which is why a finding is written as a **tuning instruction rather than an error message**. "invalid cid" sends somebody hunting. What comes out instead is a work item:

> `roles/viewer_agent.md`, `## What you emit` names the id field `vw_id` where the envelope needs `cid` — fix_class: `prompt_wording`

Every finding therefore carries two fields the rest of the sentence exists to earn:

**`prompt` — which file, and which section of it.** Derived, never guessed. The agent's own role file always; the section by matching the check to the part of the contract it tests. All thirty role prompts carry the same seven `##` headings, and that uniformity is what makes the pointer mechanical rather than a suggestion.

**`fix_class` — what kind of work this is**, so a person can batch it:

| class | what it means |
|---|---|
| `prompt_wording` | an edit to the named section |
| `missing_example` | the worked example does not demonstrate the case — established by **reading** `examples/<agent>.json`, never assumed |
| `schema_gap` | the contract itself does not say; the prose half and the machine-readable half disagree |
| `engine_bug` | **no prompt change will help** |

> [!important] `engine_bug` is the class that keeps the layer honest
> Without it, a diagnostic that only knows how to point at prompts will point at a prompt for everything, and the reader will spend a day rewording a sentence that was never the problem. The frame collision is the canonical case: no wording could have let a blind fan-out call know its siblings' counters, so the fix was owner-scoped ids in the canon table and nothing else. On the live run the one `engine_bug` was `subloc_`, where two calls of one fan-out were handed the same place and minted the same id from it, with the finding's `prompt` field reading *none* and naming `canon.py` instead. That is the layer declining to send work to the wrong place.

## What it is not

**It is not a gate.** It does not stop a run, fail a build, block a wave, repair an artifact, rewrite a response or touch the store. `storyatom check` **always exits zero**, including when it fails at its own job — a project with no artifacts, an unreadable record and a half-written record file all get the same answer: say so, print what there is, return zero.

> [!danger] The exit code is a design decision, not an oversight
> The moment this exits non-zero it becomes a thing people route around — a `|| true` in a script, a skipped step in CI, an argument about whether a finding counts. **It is worth exactly as much as it is read**, so it costs nothing to run and refuses nothing. A run that finished badly is not a run that failed here; it is a run with something to read.
>
> This is also the reason it is not a fourth mechanical exception to [[Pipeline v1.5]]'s constraint 1. The three exceptions there are things the *pipeline* does while a run is happening. This does not run during a run at all, has no authority over anything, and writes only under `diagnose/`. It is not permitted to judge for the same reason they are not — see below — but it is not standing in the run's way to begin with.

**It is not a quality judge.** The governing rule is one line: **observe SHAPE, never judge CONTENT.** Id grammar, namespace ownership, pointer targets, tag vocabulary, envelope keys, collisions, coordinate mode, wave-7 field disjointness — protocol facts, every one of them checkable without an opinion about whether a character is well drawn. The moment a check would have to read a sentence and decide whether it is any good, the check does not belong here; that question belongs to a person, or to [[assistant_agent]]'s gate report.

**It is not a second source of truth.** Everything a check tests, it reads from the thing that already states it — the roster spec for namespaces, kind, fan-out and patch fields; [[Canon and Naming v1.5]] for the grammar and the tag vocabulary; the role prompts for the coordinate mode; the examples for whether the declared shape is actually demonstrated. A harness that hardcoded what `cast_agent` emits would drift the first time somebody edited the roster, and would then be confidently wrong in the one place nobody would think to check.

## The observation is kept, and that is the product

Ninety-one findings were computed and lost in one week because the run that produced them crashed. **Console output that dies with the terminal is the same as no output at all.** So an observation is a file, written under `diagnose/` and never written over something older, and the newest is copied — not linked — to `latest.json`, because a pointer is one more thing that can go stale in a layer whose entire promise is that what it wrote down stays true.

Every observation records **what it was observing**: the run, the scope, the freedom tier, the commit of the code that took the observation, and a hash of the prompt set — overall and per agent.

> [!important] The prompt hash is what makes tuning measurable rather than believed
> Two observations either were or were not made against the same instructions, and only the record can say which. Without it, `compare` cannot tell a **better** prompt from a **different** one, and every improvement is an anecdote. Where the prompt set moved between two runs, the comparison names the agents whose prompts changed, so a gain can be attributed instead of assumed — and two observations taken across an unacknowledged prompt edit are not like for like, so a comparison that reported them as before-and-after would be a measurement that quietly lies.

`compare` answers the one question at the end of the loop: **did it help?** Findings gone, findings new, findings unchanged, counts moved. `instance_collision 142 → 0` is the headline the whole layer was built to print.

Which is also why a finding's identity cannot include its numbers. `142 of 212 frame ids collide` before an edit and `3 of 212` after are **one finding whose count fell**, not one finding gone and one finding new — so the digits are normalised out of the key, and what a reader sees is a number moving.

## First cause, not a flat list

A record that lists a wave-2 fault and the wave-6 fault it caused as peers wastes the reader, who then goes and fixes the symptom. On the live run, `frame_agent` produced **885 dangling prose pointers** — by a wide margin the loudest thing on the page — and all 885 were downstream of one wave-1 finding about `vis_`.

So every finding is marked **first cause** or **consequence**, and the link is *derived rather than guessed*: the canon table names the sole minting agent of every namespace and the wave it mints at, so a finding naming `state_0031` names [[states_agent]] at 3.5, and if that agent already has a finding of its own then this one sits downstream of it. The namespaces that drew the link are kept on the record, so a reader can see **why** and disagree.

The reading surface is ordered the way the work is done rather than the way the run happened: the headline first cause, then the work list grouped by `fix_class` and by the file it points at — open one prompt, make every edit it needs, close it — then the per-agent table whose load-bearing column is **GAP**, `212 emitted and 70 landed`, a sentence that says everything without a single finding being read.

> [!warning] What is clean is named too, and kept separate from what was never looked at
> A record listing only faults gives no way to tell a healthy agent from an agent nobody observed, and those two want opposite responses: one is finished and one has not started.

## Noise is the failure mode

A check that always fires is a check that stops the record being read, and a record nobody reads is worth nothing whatever it found. Two rules follow.

**Findings aggregate.** One finding per (agent, check, class of offender), carrying a count and a sample — never one per node. Eight hundred and eighty-five dangling pointers are one line with a number on it.

**A check with nothing trustworthy to compare against stays silent.** The pointer checks do nothing when no ids were loaded; the coordinate-mode check does nothing when the role prompts were not supplied. Reporting everything because it knows nothing is the way a diagnostic makes itself ignorable.

## Decisions taken

- ✅ **it always exits zero**, and it must keep doing so — including when it fails at its own job
- ✅ **shape only.** A check that would have to read a sentence and form an opinion is out of scope by construction
- ✅ **the contract is derived, never restated** — from the roster spec, canon, the role prompts and the examples
- ✅ **findings are stored, not printed**, and never over something older
- ✅ **prompt-set hashes on every observation**, so a comparison can say whether it is comparing like with like
- ✅ **first cause versus consequence**, derived from namespace ownership rather than guessed
- ✅ **aggregate, sample and count** — one finding per class of offender, never one per node
- ❌ a severity in the contract. A check has no opinion; the report layer classifies by *what happened to the node* — gone, or present with a broken join, or present and merely hard to find — which is a protocol fact and stays in the renderer

## Open

- **Nothing calls it automatically.** Like [[assistant_agent]]'s gate report, it is run when somebody runs it. A run that finishes badly and is never observed is indistinguishable from one that finished well.
- **A comparison needs two runs of the same shape.** Different project, scope or freedom tier and the delta is not a before-and-after; the counts are still computed, and the record says not to trust them as one.
- **It reads artifacts, not the graph.** What an agent *emitted* and what *landed in the store* are different numbers, and the GAP column is currently the only place the second one is spoken for.

## Related

[[Pipeline v1.5]] · [[Agent Roster v1.5]] · [[Canon and Naming v1.5]] · [[Context Assembly v1.5]] · [[Architecture v1.5]] · [[assistant_agent]] · [[Agent Graph and Context Engine]] · [[Story Atom]]
