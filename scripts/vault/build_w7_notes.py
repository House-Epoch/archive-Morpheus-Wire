# -*- coding: utf-8 -*-
"""Generate the five operational prompt notes for the wave-7 lenses + assistant_agent.

Everything verbatim is READ OFF DISK here rather than retyped, so a re-run refreshes
the notes against whatever the repo says then.
"""
import sys, pathlib, json

ROOT = pathlib.Path(r"C:/Users/thriv/Documents/Project Box/0.creation engine/story-atom")
VAULT = pathlib.Path(
    r"C:/Users/thriv/Documents/Project Box/0.creation engine/Creation Engine/06_planning/Story Atom v1.5/prompts"
)
sys.path.insert(0, str(ROOT))

from storyatom.waves.spec import AGENTS, PATCH_TARGETS, PATCH_FIELDS
from storyatom.context import working_set
from storyatom.agents import roles

COMMIT = "8c30b5d"
PROMPTS = roles.default_prompts()
SCOPES = ("full-feature", "feature-length", "short-film", "comic", "trailer")


def fence(text: str, lang: str = "") -> str:
    """A fenced block whose fence is always longer than anything inside it."""
    longest = 0
    run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    bar = "`" * max(3, longest + 1)
    return f"{bar}{lang}\n{text.rstrip()}\n{bar}"


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def overlays(agent: str) -> list[tuple[str, pathlib.Path]]:
    from storyatom.policy import resolve_policy
    found = []
    for sc in SCOPES:
        pol = resolve_policy("balanced", sc, project="p", run="r")
        p = PROMPTS.overlay_path(agent, pol)
        if p.is_file():
            found.append((sc, p))
    return found


# --------------------------------------------------------------------------- #
# The wave-7 lenses
# --------------------------------------------------------------------------- #

SEG_ROWS_HEAD = (
    "| # | Segment | Arrives | What is in it **for this agent** |\n"
    "|---|---|---|---|\n"
)

WAVE1 = "`aes_` · `vis_` · `cul_` · `spc_`"
WAVE2 = "`cast_` · `age_` · `xtr_` · `crd_` · `loc_` · `subloc_` · `prop_` · `mode_`"
DIALOGUE = "`dlg_` then `dlgx_`, as **two blocks, never one list**"
LENSES = ("`chr_` · `lane_` · `rel_` · `fac_` · `nar_` · `ke_` · `cfl_` · `thm_` · `lore_`, "
          "then wave 3.5's `arc_` · `vw_` · `mov_` · `state_`")
CUT = "`scene_` · `cut_` · `page_` · `beat_` · `evt_` · `panel_`"

# What each wave-7 role prompt does with the dialogue extract in its own table.
DIALOGUE_NOTE = {
    "atmosphere_agent":
        "This prompt names it nowhere at all — its row 5 is *`chrono_index`, `state_`*. "
        "`dlg_` and `dlgx_` arrive anyway, in their own segment, above the lens registries.",
    "blocking_agent":
        "This prompt folds it into its row 5 — *wave-3 and 3.5 registries — `chrono_index`, "
        "`dialogue_extract` with the `dlgx_` lines authored at 3.2* — so the material is "
        "described but the segment is not: it arrives **before** segment 5, at 4.5, as two "
        "blocks that are never merged.",
    "sfx_agent":
        "This prompt folds it into its row 5 — *`dialogue_extract` with `delivery`, the "
        "wave-3.2 `dlgx_` authored lines with their `delivery`, and the narration entries* — "
        "so the material is described but the segment is not: it arrives **before** segment 5, "
        "at 4.5, as two blocks that are never merged. That matters for this lens more than for "
        "the others, because `dlg_` and `dlgx_` are two of its five load-bearing inputs.",
    "state_tracker_agent":
        "This prompt names it nowhere at all — its row 5 is *`state_` in full, `chrono_index`, "
        "`mov_`*. `dlg_` and `dlgx_` arrive anyway, in their own segment, above the lens "
        "registries; neither is load-bearing for this lens.",
}


def own_table_numbers(agent: str) -> list[str]:
    """The segment numbers the role prompt's own 'What you are reading' table lists."""
    import re
    text = read(ROOT / "agent_prompts" / "roles" / f"{agent}.md")
    return re.findall(r"^\|\s*([0-9]+(?:\.[0-9]+)?)\s*\|", text, re.M)


def segment_table(agent: str, seg9: str, ask_note: str) -> str:
    spec = AGENTS[agent]
    joined = working_set.prefixes_for(spec.load_bearing, exclude=PATCH_TARGETS)
    has_source = "source" in spec.load_bearing
    field_word = "value" if len(spec.patch_fields) == 1 else "values"
    source_cell = (
        "The whole coordinate grid, at full width, untrimmed — nothing is cut out for this "
        "agent and nothing is withheld. **`source` is on this agent's `load_bearing` row**, "
        "and the role prompt leans on it: attested staging survives nowhere else after wave 6. "
        "**Artifact** (intake)."
        if has_source else
        "The whole coordinate grid, at full width, untrimmed. It arrives whether or not the "
        "roster lists `source` as load-bearing — every agent in the system gets the whole "
        "source — and for this agent the roster does **not** list it. **Artifact** (intake)."
    )
    rows = [
        ("1.0", "`SEG_SYSTEM` — the generic system framing", "**yes**, and it is the *system* turn — segments 2 onward are the user turn",
         "`GENERIC_SYSTEM`, byte-identical for all twenty-nine agents. **Authored** — see [[The Payload — What Every Agent Is Handed]] §2."),
        ("2.0", "`SEG_SOURCE` — the normalized source", "**yes**", source_cell),
        ("2.5", "`SEG_POLICY` — the resolved run policy", "**yes**",
         "`RunPolicy.directive_block(source_rows=…)` — scope, freedom tier, bands, grain, frame budget. Byte-identical for every agent in the run. **Authored** — [[The Payload — What Every Agent Is Handed]] §3."),
        ("3.0", "`SEG_WAVE1` — wave-1 registries", "**yes**", f"{WAVE1}. **Artifact.**"),
        ("4.0", "`SEG_WAVE2` — wave-2 registries", "**yes**", f"{WAVE2}. **Artifact.**"),
        ("4.5", "`SEG_DIALOGUE` — the dialogue extract", "**yes**", f"{DIALOGUE}. Under STRICT the `dlgx_` block is empty, and that emptiness is how a STRICT run is checked. **Artifact.**"),
        ("5.0", "`SEG_LENSES` — wave-3 registries", "**yes**", f"{LENSES}. **Artifact.**"),
        ("6.0", "`SEG_CUT` — the cut so far", "**yes**",
         f"{CUT} — the wave-4 container this chunk is one of, and the wave-5 atoms beneath it. Only the namespaces this medium actually minted hold nodes. **`frame_` is deliberately absent**: it is the largest namespace in the system, it is per-chunk data, and a patch onto anything carried here would move the shared prefix under every sibling call still in flight. **Artifact.**"),
        ("7.0", "`SEG_ROLE` — the role prompt", "**yes**, in the **user** turn",
         "Four pieces in this order: `agent_prompts/roles/" + agent + ".md` (§3 below) · the scope overlay (§4 below) · `agent_prompts/creative/<tier>.md` · the standing instruction. **Authored** — the shared three are in [[The Payload — What Every Agent Is Handed]] §4."),
        ("8.0", "`SEG_MANDATE` — the output mandate", "**yes**",
         "The **patch** mandate, composed from this agent's own spec row — `roles._patch_mandate`. It names `" + "`, `".join(spec.patch_fields) + "` as the only legal `field` " + field_word + " and `" + "`, `".join(PATCH_TARGETS) + "` as the only legal patch target, then closes on the worked example in §5 below. **Authored** — [[The Payload — What Every Agent Is Handed]] §5."),
        ("9.0", "`SEG_SLICE` — the per-item slice", "**yes** — this is the whole of what makes one call of the fan-out differ from the next", " ".join(seg9.split())),
        ("9.5", "`SEG_ANCHOR` — the role anchor", "**yes**",
         "`# YOUR JOB, RESTATED` over `roles.role_anchor(\"" + agent + "\", <the assembled segment 7>)` — this prompt's opening line, its first named failure, and the namespace clause read off the spec (for a wave-7 lens: *you mint nothing and you have no prefix*). **Derived**, never authored separately."),
        ("10.0", "`SEG_ASK` — the ask", "**yes**", " ".join(ask_note.split())),
    ]
    # A markdown table row must be one physical line. Every cell is collapsed here
    # rather than relied on to be written flat, because the long ones are authored
    # as wrapped prose above.
    body = SEG_ROWS_HEAD + "\n".join(
        "| " + " | ".join(" ".join(str(cell).split()) for cell in row) + " |"
        for row in rows
    )
    tail = f"""

**The working set at segment 9, resolved exactly.** `spec.load_bearing` for `{agent}` is
`{spec.load_bearing}`. `working_set.prefixes_for` drops the entries that are not namespaces,
and `runner._working_set_lines` calls it with `exclude=PATCH_TARGETS`, so what the join
actually runs over is:

- **`load_bearing`** → `{spec.load_bearing}`
- **`prefixes_for(load_bearing)`** → `{working_set.prefixes_for(spec.load_bearing)}`
- **`prefixes_for(load_bearing, exclude=PATCH_TARGETS)`** → `{joined}`

`frame_` drops out of the join not because it is unimportant but because it is the *seed*:
the chunk's frames are already rendered above, under `## THIS CHUNK'S FRAMES`, and the join
starts from them.{" `source` drops out too, because it is not a namespace — segment 2 already carries the whole grid." if has_source else ""}

Everything in the working set is **also above**, in the registries at segments 3 through 6,
byte for byte unchanged. The duplication is the point: it is what keeps segments 1–8
identical across the whole fan-out while the resolved objects ride at 9, which is per-call
by construction.

> [!warning] The role prompt's own **What you are reading** table is short by two segments
> `{agent}`'s segment 7 (§3 below) enumerates what it is reading as
> `{" · ".join(own_table_numbers(agent))}`. The payload that actually arrives is
> `1 · 2 · 2.5 · 3 · 4 · 4.5 · 5 · 6 · 7 · 8 · 9 · 9.5 · 10`. Two segments are missing from
> the agent's own account of itself:
>
> - **2.5, the resolved run policy.** It moved out of segment 7 and into the shared region
>   and no wave-7 role prompt's table was updated. It is not optional and it is not small —
>   scope, freedom tier, bands, grain and the frame budget all ride there, *ahead* of every
>   registry. See [[The Payload — What Every Agent Is Handed]] §3.
> - **4.5, the dialogue extract.** {DIALOGUE_NOTE[agent]}
>
> Neither is a bug in assembly — both segments verifiably arrive. It is the **role prompt**
> that under-describes the payload, and this note reports the gap rather than repairing it.
"""
    return body + tail


def wave7_note(agent: str, *, blurb: str, seg9: str, ask_note: str,
               emits: str, upstream: str, downstream: str,
               extra: str = "") -> str:
    spec = AGENTS[agent]
    role_text = read(ROOT / "agent_prompts" / "roles" / f"{agent}.md")
    example_path = ROOT / "agent_prompts" / "examples" / f"{agent}.json"
    example = read(example_path) if example_path.is_file() else None
    ovl = overlays(agent)

    siblings = [n for n in ("blocking_agent", "atmosphere_agent", "sfx_agent",
                            "state_tracker_agent") if n != agent]

    parts = [f"""---
tags: [story-atom/v1.5, prompts, agent/{agent}, wave/7]
---

# {agent} — the prompt, verbatim

> [!info] What this note is
> The **operational** note for `{agent}`: exactly what this agent is handed on a real call,
> with every authored word of it reproduced verbatim. Why it is shaped this way is a
> different document — [[Story Atom v1.5/{agent}|{agent} (design note)]].
> Everything `{agent}` shares with the other twenty-eight agents is documented once, in
> [[The Payload — What Every Agent Is Handed]]; this note carries only what is its own.
> Read off `agent_prompts/roles/{agent}.md`, `agent_prompts/examples/{agent}.json`,
> `storyatom/waves/spec.py` and a **real assembled payload**, at commit `{COMMIT}`.

---

## 1 · What this agent is for

{blurb}

| | |
|---|---|
| Wave | **7** |
| Kind | `{spec.kind}` |
| Model | `{spec.model}` |
| Fan-out | `{spec.fanout}` — one call per unit of the scope's wave-4 container (`scene_` under film, `page_` under comic, `cut_` under trailer), resolved by `fanout_over_for` |
| Schedule | {"**serial** — `runs_chained` is True, so chunk N+1 is assembled only after chunk N has returned" if spec.runs_chained else "**parallel** — `runs_chained` is False, every chunk goes out at once"} |
| Chunk handoff | `{spec.chunk_handoff}` |
| Emits | `{spec.emits}` — it mints nothing and has no namespace |
| Patches | {", ".join(f"`{f}`" for f in spec.patch_fields)} on `{"`, `".join(PATCH_TARGETS)}` nodes |
| Scope-sensitive | {"**yes**" if spec.scope_sensitive else "no"} |
| Reads images | {"yes" if spec.reads_images else "no — images ride at waves 1 and 2 only, and `assembly.build` **raises** rather than dropping one passed here"} |
| Freedom-gated | {"yes" if spec.freedom_gated else "no — wave 3.2 is the only gated wave"} |

---

## 2 · What it is handed — all thirteen segments

Every one of the thirteen segments arrives for this agent. Verified by assembling a real
payload for three consecutive chunks of the live `interknotted-ep1` store under
`balanced` × `comic` (1,503 source rows): the segment list came back
`1, 2, 2.5, 3, 4, 4.5, 5, 6, 7, 8, 9, 9.5, 10` on every call, one `prefix_hash` across all
three, one `shared_prefix_hash`, and `payload.images == []`.

{segment_table(agent, seg9, ask_note)}
{extra}
---

## 3 · The role prompt, verbatim and entire

`agent_prompts/roles/{agent}.md`, copied whole. This is the first and largest piece of
segment 7. It is followed — in the same segment, in the user turn — by the scope overlay
(§4), then `agent_prompts/creative/<tier>.md`, then the standing instruction; the last two
are the same for every agent in the system and are reproduced in
[[The Payload — What Every Agent Is Handed]] §4.

{fence(role_text, "markdown")}

---

## 4 · The scope overlay
"""]

    if ovl:
        parts.append(
            "\nAn overlay is appended **below** the role prompt inside segment 7, so where an "
            "overlay and the role prompt disagree the agent reads both and the overlay is the "
            "later word by position only — nothing resolves the contradiction for it.\n"
        )
        for sc, p in ovl:
            parts.append(f"\n### `{sc}` — `agent_prompts/scope/{sc}/{agent}.md`\n\n"
                         + fence(read(p), "markdown") + "\n")
    else:
        parts.append(f"""
**There is none, for any scope.** `agent_prompts/scope/<scope>/{agent}.md` does not exist
under `full-feature`, `feature-length`, `short-film`, `comic` or `trailer`, so
`PromptSet.overlay_path` reads nothing and `role_prompt` appends nothing between the role
file and the freedom directive. The five overlay files that do exist in the repo are for
`chrono_agent`, `dlgx_agent` and `scene_agent` only.

That is not the same as this agent being scope-blind. `{agent}` **is** `scope_sensitive`,
and the medium reaches it three other ways: it decides which container the fan-out runs
over (`scene_` / `page_` / `cut_`), it filters every registry read, and it is stated in the
resolved run policy at segment 2.5. What the medium changes about the *job* is written into
the role prompt itself, in the per-scope table above and in the trailer paragraph beside it,
rather than into an overlay file.

Were an overlay ever written for it, it would be appended **below** the role prompt inside
segment 7 — so where an overlay and the role prompt disagree, the agent reads both.
""")

    parts.append("\n---\n\n## 5 · The worked example, verbatim\n")
    if example is None:
        parts.append(f"\n**There is none.** `agent_prompts/examples/{agent}.json` is not on "
                     "disk, so `_with_example` appends nothing and segment 8 ends on "
                     "`has_more`.\n")
    else:
        parts.append(f"""
`agent_prompts/examples/{agent}.json`, embedded **verbatim and not re-serialised** at the end
of segment 8 under the heading `## A worked answer — \\`{agent}\\``. `PromptSet.example_document`
checks only that it parses; a file that does not raises `MalformedExample` before the call is
billed. It is the last thing read before segment 9.

{fence(example, "json")}
""")

    parts.append(f"""
---

## 6 · What it emits

{emits}

---

## 7 · Links

- **[[Story Atom v1.5/{agent}|{agent} — the design note]]** — why the lens is shaped this
  way. Do not read this note for that; read it for what is on the wire.
- **[[The Payload — What Every Agent Is Handed]]** — segments 1, 2.5, the shared half of 7,
  8, 9.5 and 10, verbatim, once.
- **[[Prompts Index]]** · **[[Agent Roster v1.5]]** · **[[Context Assembly v1.5]]** ·
  **[[Canon and Naming v1.5]]** · **[[Architecture v1.5]]**

**Immediately upstream** — {upstream}

**Immediately downstream** — {downstream}

**Siblings on the same nodes, in the same wave** — {" · ".join(f"[[prompts/{s}|{s}]]" for s in siblings)}.
Four lenses patch the same `frame_` nodes with no merge step, and the only reason that is
safe is that `{"`, `".join(PATCH_FIELDS)}` are disjoint. This agent is blind to all three:
their writes are withheld from its slice, on its own frames and on the boundary frame.
""")
    return "".join(parts)


# --------------------------------------------------------------------------- #

NOTES = {}

NOTES["atmosphere_agent"] = wave7_note(
    "atmosphere_agent",
    blurb="""`atmosphere_agent` is one of the four wave-7 frame lenses. It runs once per chunk — one
`scene_` under film, one `page_` under comic, one `cut_` under trailer — and it answers what
physical condition that chunk is happening under and how the condition bends the look. It
mints nothing: it patches `light` and `weather` onto the `frame_` nodes `frame_agent`
composed at wave 6, and nothing else, on no other node.

It is the third tier of visual register — `aesthetic_agent` set what the piece looks like and
refuses, `visuals_agent` made that executable as palette roles, and this lens supplies the
per-chunk variation the other two deliberately left out. Its continuity claim is that **the
light is continuous within a chunk and free to change between chunks**, which is exactly why
nothing from the chunk before it is handed to it.""",
    seg9="""`# YOUR SLICE` carrying, in this order: the chunk node as the store holds it · `## THIS CHUNK'S
FRAMES — N, in delivery order`, each frame **as `frame_agent` composed it**, with all six
wave-7 fields (`position`, `bearing`, `light`, `weather`, `sound`, `state`) withheld ·
`## YOUR WORKING SET`, the chunk's and the frames' `aes_`, `vis_` and `chr_` ids resolved ·
`## NAMED AND NOT DECLARED` where any of those ids resolve to nothing. **No `## THE CHUNK
BEFORE YOURS` block at all** — `chunk_handoff` is `none`, and the role prompt says so out
loud. **Artifact**, and per-call by construction.""",
    ask_note="""`# THE ASK` over one line: *Your subject for this call is `<chunk>`, in the slice above. Answer
for it and for nothing else…* There is **no id-space tail** — `_id_space` returns `""` for an
agent whose `namespaces` is empty, and this agent's is. **Artifact** (per-call).""",
    emits="""**Patches only. No nodes, no ids, no namespace.**

| | |
|---|---|
| Fields it owns | `light` and `weather`, and nothing else |
| Legal patch target | a `frame_` node **listed in its own slice at segment 9** — never the `scene_` / `page_` / `cut_` it was handed, which rides in segment 6 of every sibling call still in flight |
| Ids it may mint | **none**. It has no prefix |
| Envelope | `{"cid": "frame_scene_0012_0001", "field": "light", "value": …}` |

`hour`, `shadow`, `temperature`, `air`, `mood`, `palette_shift`, `inherited_from`,
`scene_condition` and `progression` are keys **inside** `value` — a patch naming one of them
as its `field` is refused and nothing is written. The chunk-level block rides under a `chunk`
key inside the value, on the chunk's **first** frame.""",
    upstream="""`frame_agent` (wave 6, `frame_` — the nodes this lens patches; *owed*,
its note is being rewritten) · [[prompts/aesthetic_agent|aesthetic_agent]] (`aes_`, and its
`restraint` field is the one this lens is warned it will drift from) ·
[[prompts/visuals_agent|visuals_agent]] (`vis_` — the palette **roles** that make
`palette_shift` writable at all) · `chrono_agent` (`chr_` — the only
thing in the payload that says what hour it is; *owed*).""",
    downstream="""**Nothing.** Wave 8 is the mechanical package and dispatches no agents, so a wave-7 patch is
read by the renderer and the wiki and by no further lens.""",
    extra="""
> [!warning] The role prompt and the worked example disagree about `continuity_from`
> Segment 7 removed the field outright — *"There used to be a `continuity_from` field here…
> It is gone rather than left as a field only a guess can fill"* — and the **You must not**
> list forbids writing what the chunk inherited from the one before it. The worked example at
> segment 8, which is the **last thing read before the slice**, still carries
> `continuity_from` inside its `chunk` block on **both** patches. Segment 8 is the document
> the mandate itself says is unambiguous about keys. Reproduced below exactly as it ships;
> this note reports the disagreement and repairs nothing.
""",
)

NOTES["blocking_agent"] = wave7_note(
    "blocking_agent",
    blurb="""`blocking_agent` is one of the four wave-7 frame lenses. It runs once per chunk — one
`scene_` under film, one `page_` under comic, one `cut_` under trailer — and it says where
every body and every object in that chunk's frames stands, how it is posed, and how it sits
against the others and against the place. It mints nothing: it patches `position` (per frame)
and `bearing` (once per chunk, on the chunk's first frame) onto `frame_` nodes.

It is the only wave-7 lens with **two** fields, and the only one that reads the source rows as
a first-class input rather than as background — attested staging (*he crossed to the window
before answering*) survives nowhere else after wave 6. It is handed the previous chunk's last
frame, and that costs no ordering at all: every frame existed before wave 7 opened, so its
fan-out still runs at full width.""",
    seg9="""`# YOUR SLICE` carrying, in this order: the chunk node · `## THIS CHUNK'S FRAMES — N, in
delivery order`, each **as `frame_agent` composed it** with all six wave-7 fields withheld ·
`## YOUR WORKING SET`, the `mov_`, `loc_` and `subloc_` ids resolved · `## NAMED AND NOT
DECLARED` where any resolve to nothing · **`## THE CHUNK BEFORE YOURS — <chunk>, its last
frame`**, rendered last, closest to the anchor and the ask, with **all six** patch fields
withheld from it (`position`, `bearing`, `light`, `weather`, `sound`, `state`) because none
of them is this lens's declared handoff. On the first chunk of the piece the block reads
`## THE CHUNK BEFORE YOURS — none`. **Artifact**, per-call.""",
    ask_note="""`# THE ASK` over one line: *Your subject for this call is `<chunk>`, in the slice above…* No
id-space tail — `_id_space` returns `""` where `spec.namespaces` is empty. **Artifact**
(per-call).""",
    emits="""**Patches only. No nodes, no ids, no namespace.**

| | |
|---|---|
| Fields it owns | `position` and `bearing`, and nothing else |
| `position` | one patch **per frame**, on every frame in the chunk |
| `bearing` | **one patch for the whole chunk**, landing on the chunk's first frame |
| Legal patch target | a `frame_` node listed in its slice. Never the `scene_` / `page_` / `cut_` — that node rides in segment 6 of every sibling call in flight, and a patch onto it stops the run |
| Ids it may mint | **none**. It has no prefix |

`staging`, `mark` and `bearings` are keys **inside** `value` — naming one of them as `field`
is refused and nothing is written. The mandate at segment 8 states both facts independently
of the role prompt, because it is composed from the spec row rather than read from a file.""",
    upstream="""`frame_agent` (wave 6, `frame_` — the nodes it patches; *owed*) ·
[[prompts/movement_action_agent|movement_action_agent]] (`mov_` — the motion each instant is an
instant *of*, and this lens's strongest evidence) · [[prompts/location_agent|location_agent]]
(`loc_` **and `subloc_`**, and their wraps — the sub-location is what says a room contains
anything, and it was the one load-bearing input missing from the spec row until it was added).""",
    downstream="""**Nothing.** Wave 8 is the mechanical package and dispatches no agents.""",
    extra="""
> [!note] `view` is *not* this lens's field, deliberately
> `frame_agent` keeps `view`: it is one of the four terms of a composition, it is written as an
> edge as well as a field, and `atmosphere_agent` needs to read it at the instant blocking would
> be writing it. Since `PATCH_FIELDS` is withheld from **every** wave-7 slice, making `view`
> blocking's field would hand atmosphere a superseded value with no way to know it was
> superseded. `bearing` — which side of the *place* the staging is measured from — is the field
> that exists instead, and it does not overrule `view`.
""",
)

NOTES["sfx_agent"] = wave7_note(
    "sfx_agent",
    blurb="""`sfx_agent` is one of the four wave-7 frame lenses. It runs once per chunk — one `scene_`
under film, one `page_` under comic, one `cut_` under trailer — and it answers what that chunk
is *heard* as: the bed under it, the effects in it, how the voices land, and where the sound
stops. It mints nothing: it patches the single field `sound` onto `frame_` nodes.

It is structurally a reader of `mov_` rather than an inventor: every effect must point at a
`mov_` id, a `prop_`/`mode_`, a `dlg_` or a `dlgx_`, and *sound with no source is score, not
effect*. Nothing is handed to it from the chunk before, and that is the honest shape of the
job — `silence` is defined against what came before it **inside** the chunk, which is the span
this call already holds.""",
    seg9="""`# YOUR SLICE` carrying, in this order: the chunk node · `## THIS CHUNK'S FRAMES — N, in
delivery order`, each **as `frame_agent` composed it** with all six wave-7 fields withheld ·
`## YOUR WORKING SET`, the `mov_`, `dlg_`, `dlgx_` and `aes_` ids resolved · `## NAMED AND NOT
DECLARED` where any resolve to nothing. **No `## THE CHUNK BEFORE YOURS` block at all** —
`chunk_handoff` is `none`. **Artifact**, per-call.""",
    ask_note="""`# THE ASK` over one line: *Your subject for this call is `<chunk>`, in the slice above…* No
id-space tail — `spec.namespaces` is empty. **Artifact** (per-call).""",
    emits="""**Patches only. No nodes, no ids, no namespace.**

| | |
|---|---|
| Field it owns | `sound`, and nothing else — one patch per frame |
| Legal patch target | a `frame_` node listed in its slice. **Never** the `scene_` / `page_` / `cut_`: `scene_0001.sound` is the patch that actually stopped a live run, because `scene_` rides in segment 6 and the next chunk's call then hashed a prefix that had moved under it |
| Ids it may mint | **none**. It has no prefix |

`ambience`, `effects`, `voice_treatment`, `perspective`, `silence`, `sound_bed`,
`progression` and `signature` are keys **inside** `value` — naming one of them as `field` is
refused. The chunk-level block rides under a `chunk` key inside the `sound` value, on the
chunk's first frame.""",
    upstream="""`frame_agent` (wave 6, `frame_` — the nodes it patches; *owed*) ·
[[prompts/movement_action_agent|movement_action_agent]] (`mov_` — where nearly every effect
comes from) · [[prompts/dialogue_agent|dialogue_agent]] (`dlg_`, with `delivery`, which
`voice_treatment` elaborates and never overrules) · [[prompts/dlgx_agent|dlgx_agent]] (`dlgx_`
— lines authored at 3.2 land in the frame and are heard exactly as quoted ones are) ·
[[prompts/aesthetic_agent|aesthetic_agent]] (`aes_`, and what the piece refuses).""",
    downstream="""**Nothing.** Wave 8 is the mechanical package and dispatches no agents.""",
)

NOTES["state_tracker_agent"] = wave7_note(
    "state_tracker_agent",
    blurb="""`state_tracker_agent` is one of the four wave-7 frame lenses, and the only one in the whole
system whose calls do **not** run in parallel with each other. It runs once per chunk — one
`scene_` under film, one `page_` under comic, one `cut_` under trailer — and it answers which
`state_` every subject is in and which `mode_` every prop is in, across that chunk's frames in
**delivery order**. It mints nothing: it patches the single field `state` onto `frame_` nodes.

`states_agent` authored the appearances at 3.5 and `prop_agent` authored the modes at wave 2;
this lens decides *which one is true where*. Its `chunk_handoff` is `exit_state` — the previous
chunk's closing value of **its own field**, which is a predecessor *call's* answer rather than
an earlier wave's material — so `runs_chained` is True and the runner sends its calls one at a
time, in chunk order. That serialisation is the price of the only continuity in the piece that
survives a cut.""",
    seg9="""`# YOUR SLICE` carrying, in this order: the chunk node · `## THIS CHUNK'S FRAMES — N, in
delivery order`, each **as `frame_agent` composed it** with all six wave-7 fields withheld ·
`## YOUR WORKING SET`, the `state_`, `mode_`, `mov_` and `chr_` ids resolved · `## NAMED AND
NOT DECLARED` where any resolve to nothing · **`## THE CHUNK BEFORE YOURS — <chunk>, its last
frame`**, rendered last. On that boundary frame **five** fields are withheld and one is kept:
*`Its \\`state\\` is the closing state you inherit — written by the call for <chunk>, which has
already returned. Your calls run in chunk order, one after another, so this is the real handoff
and not a placeholder.`* On the first chunk the block reads `## THE CHUNK BEFORE YOURS — none`.
**Artifact**, per-call.""",
    ask_note="""`# THE ASK` over one line: *Your subject for this call is `<chunk>`, in the slice above…* No
id-space tail — `spec.namespaces` is empty. **Artifact** (per-call).""",
    emits="""**Patches only. No nodes, no ids, no namespace.**

| | |
|---|---|
| Field it owns | `state`, and nothing else — one patch per frame |
| Legal patch target | a `frame_` node listed in its slice. Never the `scene_` / `page_` / `cut_` |
| Ids it may mint | **none**. It has no prefix — every `cast_`, `age_`, `state_`, `prop_` and `mode_` id it writes was declared upstream, and it only says which of them hold in which frame |

`subject_states`, `prop_states`, `carried`, `entry_states`, `changes`, `exit_states` and
`continuity_from` are keys **inside** `value` — naming one of them as `field` is refused. The
chunk-level block rides under a `chunk` key inside the value on the chunk's **first** frame,
**except `exit_states`**, which goes on its **last** frame, because that is the frame the next
chunk actually inherits from. A chunk that omits `exit_states` has cut the chain.""",
    upstream="""`frame_agent` (wave 6, `frame_`, and their **delivery order**, which is
the whole reason this wave exists; *owed*) · [[prompts/states_agent|states_agent]] (`state_`,
with each state's `cause`) · [[prompts/prop_agent|prop_agent]] (`mode_`) ·
[[prompts/movement_action_agent|movement_action_agent]] (`mov_`) ·
`chrono_agent` (`chr_` — `mov_` and `chr_` are the only two things that
can license a change mid-chunk, and `chr_` was the one input the role prompt required and the
spec row did not name until it was added; *owed*) · **and itself, one chunk back.**""",
    downstream="""**Itself, on the next chunk** — the `state` this call writes on its last frame is assembled into
the next call's segment 9. Nothing else: wave 8 is the mechanical package and dispatches no
agents.""",
)

# --------------------------------------------------------------------------- #
# assistant_agent — the half-row
# --------------------------------------------------------------------------- #

assistant_role = read(ROOT / "agent_prompts" / "roles" / "assistant_agent.md")

NOTES["assistant_agent"] = f"""---
tags: [story-atom/v1.5, prompts, agent/assistant_agent]
---

# assistant_agent — the prompt, verbatim

> [!info] What this note is
> The **operational** note for `assistant_agent`: exactly what this agent is handed, with every
> authored word of it reproduced verbatim. Why it is shaped this way is a different document —
> [[Story Atom v1.5/assistant_agent|assistant_agent (design note)]]. Read off
> `agent_prompts/roles/assistant_agent.md` and `storyatom/waves/spec.py` at commit `{COMMIT}`.

> [!warning] This agent has no payload, because it has no spec row
> `assistant_agent` is **deliberately absent** from `storyatom/waves/spec.py`. It sits outside
> the wave model, mints nothing, and is invoked by a person rather than dispatched by a wave —
> putting a row in the roster for it would make it something a runner could schedule. Three
> concrete consequences, each verified against the code rather than inferred:
>
> - `AGENTS["assistant_agent"]` raises `KeyError`, so `assembly.build` cannot be called for it
>   at all. **There is no thirteen-segment payload for this agent** and this note does not
>   invent one.
> - `roles.output_mandate("assistant_agent")` raises `ValueError` — *"'assistant_agent' is not
>   in the v1.5 roster, so there is no spec to write an output mandate from."* **Segment 8 does
>   not exist for it.**
> - `agent_prompts/examples/assistant_agent.json` is not on disk, so there is no worked example
>   either.
>
> What *does* resolve is segment 7. `roles.role_prompt("assistant_agent", policy)` works — it
> reads the role file, looks for a scope overlay (there is none for any scope), appends
> `agent_prompts/creative/<tier>.md` and closes on the standing instruction, exactly as it does
> for a dispatched agent. `roles.role_anchor` works too, and derives cleanly from the opening
> line and the first named failure; its namespace clause is **omitted** rather than invented,
> because `AGENTS.get` returns None.

---

## 1 · What this agent is for

`assistant_agent` is the control surface. Every other agent in the system authors — it reads a
payload and writes nodes that did not exist. This one authors nothing. It finds the node a
person meant, works out what else that node touches, and writes `{{node, field, before, after}}`
— small, reviewable, reversible. It runs on demand against the **stored graph** rather than
against a session: mid-run, between waves, at a gate, or three weeks after delivery.

It emits two things and neither of them is a node: a **patch set** for every request, and a
**gate report** when a gate asks for one. It proposes; it does not apply.

| | |
|---|---|
| Wave | **none** — outside the wave model |
| Spec row | **none** — deliberately absent from `waves/spec.py` |
| Model | not assigned; the tier is derived from the wave and it has none |
| Fan-out | none — it is invoked, not dispatched |
| Emits | a patch set and a gate report. **No nodes, no patches through the wave-7 patch envelope, no ids** |
| Namespace | **none, and never will have one** — every prefix belongs to a lens |
| Tools | `search`, `grep`, `link` (read) and `edit` (write, gated) |

---

## 2 · What it is handed

Not a thirteen-segment payload. The role prompt says so itself, under **What you are reading**:
the stored graph — nodes with their typed fields and prose bodies, the edges between them, and
the patch trail — plus the normalized source, plus the person's request in their words. Then:
*build a working set per request; never pull the whole graph.*

Mapped against the thirteen segments the pipeline agents get, for a reader coming from
[[The Payload — What Every Agent Is Handed]]:

| # | Segment | Arrives | Why / what instead |
|---|---|---|---|
| 1.0 | `SEG_SYSTEM` | **not through `assembly.build`** | No spec row, so `build` is never called. Whatever harness invokes this agent supplies its own framing. **Authored** where it is used. |
| 2.0 | `SEG_SOURCE` | **not as a segment** | The normalized source is available to it — immutable after intake, every coordinate in the graph points into it — but it is reached through `grep`, not handed whole. |
| 2.5 | `SEG_POLICY` | **no** | `directive_block` is composed from the run policy and the source size; this agent is not part of a run. |
| 3.0–6.0 | the four registry segments | **no** | It queries the store instead, through `search` and `link`, one working set per request. Pulling the registries whole is exactly what the role prompt forbids: *at feature scale that is thousands of nodes a turn.* |
| 7.0 | `SEG_ROLE` | **resolvable, and it is the whole of this note's §3** | `roles.role_prompt("assistant_agent", policy)` assembles cleanly: role file + (no overlay) + freedom directive + standing instruction. |
| 8.0 | `SEG_MANDATE` | **no — it raises** | `roles.output_mandate` refuses an agent the roster does not carry, before a call could be billed. |
| 9.0 | `SEG_SLICE` | **no** | Its subject is the person's request and the working set it built for it. |
| 9.5 | `SEG_ANCHOR` | **derivable, but nothing assembles it** | `role_anchor` returns a job clause and a failure clause and **omits** the namespace clause, because there is no spec row to read a prefix off. |
| 10.0 | `SEG_ASK` | **no** | The ask is the person's sentence, carried verbatim into the patch set's `request` field. |

**The only authored intake this agent has, then, is its role file** — plus, if a caller
assembles segment 7 for it, the freedom directive and the standing instruction, both of which
are reproduced once in [[The Payload — What Every Agent Is Handed]] §4.

---

## 3 · The role prompt, verbatim and entire

`agent_prompts/roles/assistant_agent.md`, copied whole.

{fence(assistant_role, "markdown")}

---

## 4 · The scope overlay

**There is none, for any scope.** `agent_prompts/scope/<scope>/assistant_agent.md` does not
exist under `full-feature`, `feature-length`, `short-film`, `comic` or `trailer`. Nor should
it: this agent runs against a store that may hold four media at once, and a per-scope re-brief
would be a claim that it is answering inside one of them.

Were one written, it would be appended **below** the role prompt inside segment 7 — so where an
overlay and the role prompt disagree, the agent reads both.

---

## 5 · The worked example

**There is none.** `agent_prompts/examples/assistant_agent.json` is not on disk. Nothing
appends it, because there is no segment 8 to append it to — `output_mandate` raises for this
agent before an example would be looked for.

The shapes it returns are specified in the role prompt's own **What you emit** section instead:
the patch set (`request`, `patches`, `alternatives`, `blast_radius`, `recommendation`), the
per-patch row (`cid`, `field`, `before`, `after`, `why`), the blast-radius row (`cid`, `hops`,
`edge_type`, `verdict`) and the gate report (`wave`, `findings`, with the eight finding kinds).

---

## 6 · What it emits

**No nodes and no ids, in any namespace, ever.**

| | |
|---|---|
| Ids it may mint | **none**. Not a new `state_`, not a `frame_`, and no namespace of its own for the gate report either — the report is a rendered view, not stored nodes |
| Fields it writes | any field on any node, **one field per `edit` call**, and only after a human has approved that specific patch set |
| The one tag its work causes | `locked/true`, set on a field when an approved patch writes it. It never changes a node's `authored_by/` |
| Re-slugging | through the rename path only — the `guid` holds, the `cid` re-slugs, and the old handle appends to `cid_history[]` |
| Coordinates | **neither extent nor evidence.** Every coordinate that passes through it is quoted from the node that already carried it, unchanged |

Applying is gated on a person, per patch set. Staleness is **marked, never cascaded**.

---

## 7 · Links

- **[[Story Atom v1.5/assistant_agent|assistant_agent — the design note]]** — why the lens is
  shaped this way.
- **[[The Payload — What Every Agent Is Handed]]** — the segments this agent is the exception
  to, and the freedom directive and standing instruction that close its segment 7.
- **[[Prompts Index]]** · **[[Agent Roster v1.5]]** · **[[Context Assembly v1.5]]** ·
  **[[Canon and Naming v1.5]]** · **[[Architecture v1.5]]** · **[[Diagnose v1.5]]**

**Upstream** — everything. It reads the whole graph and the agent notes as its schema
documentation.

**Downstream** — every agent it triggers a scoped re-run of, which carries the fields it locked
in as given. *"Editing and re-running are the same operation."*
"""

# --------------------------------------------------------------------------- #

VAULT.mkdir(parents=True, exist_ok=True)
for name, text in NOTES.items():
    out = VAULT / f"{name}.md"
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}  {len(text)} chars  {text.count(chr(10)) + 1} lines")
