"""Knowledge state: who knows what, who is wrong, and what the reader has.

Goal
----
Give the graph an axis for what a character *knows*, separate from what a
character looks like, so the pipeline can reason about the things that make a
scene tense rather than only the things that make it renderable.

Why
---
`cast_states` already models a character's visible axis — age, wardrobe,
physiological state, what they are carrying. That is the axis a renderer needs.
It is not the axis a story runs on. Dramatic irony, suspense, a lie, a reveal,
a betrayal and a mystery are all one structure: two parties hold different
information, and the gap between them is the scene. A graph with no
representation of that gap cannot tell a reveal from a restatement, cannot
notice that a character acted on something nobody told them, and cannot report
that a fact was planted and never paid off.

The modelling problem
---------------------
Absence is ambiguous, and this is the whole difficulty. "Not listed as known"
can mean three different things:

  - nobody has said either way            → unknown
  - the character has been shown not to know  → ignorant, and that is load-bearing
  - the character believes something false instead → the engine of most plots

Collapsing these into one empty set is what makes a naive implementation
useless: every lie reads as a continuity break, and every deliberate ignorance
reads as an omission. So `believes_false` is a first-class declaration, not the
absence of a `knows`, and a fact a character is *shown* not to have is recorded
by naming it in `ignorant_of` rather than by leaving it out.

The reader is a party
---------------------
`READER` participates in the ledger as a pseudo-character. Irony is precisely
the case where the reader's set and a character's set differ, so a model that
tracks only characters cannot express the effect it most needs to measure.

Nothing here rewrites the story. Every finding is a remark for the author or a
measurement for the report; a resolver that "fixed" an information asymmetry
would be deleting the plot.
"""

from __future__ import annotations

from typing import Any

# The audience, as a party to the ledger. Not a `cast_*` id because it is not a
# character in the world — it never appears in a frame and owns no wardrobe —
# but it holds and gains information exactly as a character does.
READER = "reader"


def _fact_key(raw: Any) -> str | None:
    """A fact reference, as a stable string. Accepts an id or a bare statement.

    Bare statements are accepted because forcing the agent to mint an id for
    every passing piece of information is how the declaration stops being
    written at all. A statement used consistently tracks just as well; a
    statement paraphrased between two scenes silently becomes two facts, which
    `orphan_facts` will surface as two never-paid-off plants rather than hide.
    """
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if isinstance(raw, dict):
        for key in ("fact_id", "id", "fact", "statement", "claim"):
            value = raw.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _fact_list(raw: Any) -> list[str]:
    if raw in (None, "", [], {}):
        return []
    items = raw if isinstance(raw, list) else [raw]
    seen: list[str] = []
    for item in items:
        key = _fact_key(item)
        if key and key not in seen:
            seen.append(key)
    return seen


def _party(raw: Any) -> str | None:
    """A holder of knowledge: a cast id, or the reader."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    value = raw.strip()
    if value.lower() in (READER, "audience", "viewer"):
        return READER
    return value


def normalize_holding(
    raw: Any,
    *,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "knowledge",
) -> dict[str, dict[str, list[str]]]:
    """Clean one side of a knowledge declaration into `{party: {axis: facts}}`.

    Three axes, deliberately distinct — see the module docstring on why an empty
    `knows` cannot carry all three meanings.
    """
    holdings: dict[str, dict[str, list[str]]] = {}
    if raw in (None, "", [], {}):
        return holdings

    items = raw if isinstance(raw, list) else [raw]
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        party = _party(item.get("cast_id") or item.get("party") or item.get("who"))
        if not party:
            if remarks is not None:
                remarks.append(
                    {
                        "code": "knowledge_without_holder",
                        "path": f"{path}[{index}]",
                        "message": (
                            "a knowledge entry names no holder, so it cannot be attributed; "
                            "expected a cast_* id or 'reader'"
                        ),
                    }
                )
            continue

        knows = _fact_list(item.get("knows"))
        ignorant = _fact_list(item.get("ignorant_of") or item.get("does_not_know"))

        believes_false: list[str] = []
        for entry in item.get("believes_false") or []:
            key = _fact_key(entry)
            if key:
                believes_false.append(key)

        # Holding and disclaiming the same fact is not a subtle state, it is a
        # contradiction inside a single declaration. Resolved toward `knows`
        # because that is the assertion carrying content, and remarked so the
        # author sees which one was dropped.
        overlap = [fact for fact in ignorant if fact in knows]
        if overlap and remarks is not None:
            remarks.append(
                {
                    "code": "knowledge_self_contradiction",
                    "path": f"{path}[{index}]",
                    "message": (
                        f"{party} is declared both knowing and ignorant of: "
                        + ", ".join(overlap)
                        + " — kept as known"
                    ),
                }
            )
        ignorant = [fact for fact in ignorant if fact not in knows]

        bucket = holdings.setdefault(
            party, {"knows": [], "ignorant_of": [], "believes_false": []}
        )
        for axis, values in (
            ("knows", knows),
            ("ignorant_of", ignorant),
            ("believes_false", believes_false),
        ):
            for fact in values:
                if fact not in bucket[axis]:
                    bucket[axis].append(fact)

    return holdings


def normalize_scene_knowledge(
    raw: Any,
    *,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "knowledge",
) -> dict[str, Any]:
    """Clean a scene's `knowledge` block. Returns `{}` when nothing is declared.

    An undeclared block is not a defect. Knowledge only needs stating where it
    moves, and a scene that shifts nobody's understanding is a scene with
    nothing to declare.
    """
    if not isinstance(raw, dict) or not raw:
        return {}

    entry = normalize_holding(raw.get("entry"), remarks=remarks, path=f"{path}.entry")
    exit_ = normalize_holding(raw.get("exit"), remarks=remarks, path=f"{path}.exit")

    reveals: list[dict[str, Any]] = []
    for index, item in enumerate(raw.get("reveals") or []):
        if not isinstance(item, dict):
            continue
        fact = _fact_key(item.get("fact") or item.get("fact_id") or item.get("statement"))
        if not fact:
            if remarks is not None:
                remarks.append(
                    {
                        "code": "reveal_without_fact",
                        "path": f"{path}.reveals[{index}]",
                        "message": "a reveal names no fact, so nothing can be said to have moved",
                    }
                )
            continue
        to = [p for p in (_party(x) for x in (item.get("to") or [])) if p]
        record: dict[str, Any] = {"fact": fact, "to": to}
        how = item.get("how") or item.get("via")
        if isinstance(how, str) and how.strip():
            record["how"] = how.strip()
        reveals.append(record)

    block: dict[str, Any] = {}
    if entry:
        block["entry"] = entry
    if exit_:
        block["exit"] = exit_
    if reveals:
        block["reveals"] = reveals
    return block


def knowledge_ledger(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Carry knowledge forward across scenes, in order.

    A scene's entry defaults to the previous scene's exit — knowledge persists
    unless something removes it, which is the opposite of how the visible axis
    behaves and the reason this cannot reuse the state-propagation already in
    the graph. Wardrobe does not carry unless restated; knowing does.
    """
    ledger: list[dict[str, Any]] = []
    carried: dict[str, dict[str, list[str]]] = {}

    for scene in scenes:
        scene_id = scene.get("id") or ""
        block = scene.get("knowledge") or {}

        state: dict[str, dict[str, list[str]]] = {
            party: {axis: list(facts) for axis, facts in axes.items()}
            for party, axes in carried.items()
        }

        for party, axes in (block.get("entry") or {}).items():
            bucket = state.setdefault(
                party, {"knows": [], "ignorant_of": [], "believes_false": []}
            )
            for axis, facts in axes.items():
                for fact in facts:
                    if fact not in bucket[axis]:
                        bucket[axis].append(fact)

        # A reveal moves a fact into `knows` and clears the two states it
        # displaces. Learning is exactly the transition out of ignorance or out
        # of a false belief, so leaving those in place would keep every
        # character permanently mistaken about everything they were ever
        # mistaken about.
        for reveal in block.get("reveals") or []:
            for party in reveal["to"]:
                bucket = state.setdefault(
                    party, {"knows": [], "ignorant_of": [], "believes_false": []}
                )
                if reveal["fact"] not in bucket["knows"]:
                    bucket["knows"].append(reveal["fact"])
                bucket["ignorant_of"] = [
                    f for f in bucket["ignorant_of"] if f != reveal["fact"]
                ]
                bucket["believes_false"] = [
                    f for f in bucket["believes_false"] if f != reveal["fact"]
                ]

        for party, axes in (block.get("exit") or {}).items():
            bucket = state.setdefault(
                party, {"knows": [], "ignorant_of": [], "believes_false": []}
            )
            for axis, facts in axes.items():
                for fact in facts:
                    if fact not in bucket[axis]:
                        bucket[axis].append(fact)
                if axis == "knows":
                    for fact in facts:
                        bucket["ignorant_of"] = [f for f in bucket["ignorant_of"] if f != fact]
                        bucket["believes_false"] = [
                            f for f in bucket["believes_false"] if f != fact
                        ]

        ledger.append({"scene_id": scene_id, "state": state})
        carried = {
            party: {axis: list(facts) for axis, facts in axes.items()}
            for party, axes in state.items()
        }

    return ledger


def irony_at(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Facts the reader holds that a present character does not.

    A measurement, never a flag. This gap is the effect most scenes are built
    to produce, so reporting it as a problem would be reporting the story as a
    problem. It is surfaced so an author can see where the irony actually sits
    versus where they thought they had put it.
    """
    state = entry.get("state") or {}
    reader_knows = set((state.get(READER) or {}).get("knows") or [])
    if not reader_knows:
        return []

    out: list[dict[str, Any]] = []
    for party, axes in state.items():
        if party == READER:
            continue
        blind = sorted(reader_knows - set(axes.get("knows") or []))
        if blind:
            out.append({"cast_id": party, "unaware_of": blind})
    return out


def knowledge_flags(
    scenes: list[dict[str, Any]],
    ledger: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Findings on how information moves. Reports; never repairs.

    Three failures are worth naming, and one non-failure is worth measuring:

    - a fact appears in someone's hands with no scene having put it there
    - a reveal lands on someone who already knew, which plays as a restatement
    - a fact is planted and nobody — not even the reader — ever gets it
    """
    ledger = ledger if ledger is not None else knowledge_ledger(scenes)
    flags: list[dict[str, Any]] = []

    previous: dict[str, set[str]] = {}
    revealed_anywhere: set[str] = set()
    planted: dict[str, str] = {}

    for position, entry in enumerate(ledger):
        scene = scenes[position] if position < len(scenes) else {}
        scene_id = entry["scene_id"]
        block = scene.get("knowledge") or {}
        revealed_here = {
            (reveal["fact"], party)
            for reveal in (block.get("reveals") or [])
            for party in reveal["to"]
        }

        for reveal in block.get("reveals") or []:
            revealed_anywhere.add(reveal["fact"])
            for party in reveal["to"]:
                if reveal["fact"] in previous.get(party, set()):
                    flags.append(
                        {
                            "code": "reveal_to_the_already_informed",
                            "scene_id": scene_id,
                            "severity": "warning",
                            "message": (
                                f"{party} is told {reveal['fact']!r}, which they already knew "
                                "as of the previous scene — the moment plays as a restatement "
                                "rather than a reveal"
                            ),
                        }
                    )

        for party, axes in (entry.get("state") or {}).items():
            known = set(axes.get("knows") or [])
            gained = known - previous.get(party, set())
            for fact in sorted(gained):
                planted.setdefault(fact, scene_id)
                if (fact, party) in revealed_here:
                    continue
                # First scene establishes a baseline: everything is new and none
                # of it needs a reveal to explain it.
                if position == 0:
                    continue
                flags.append(
                    {
                        "code": "knowledge_gained_off_page",
                        "scene_id": scene_id,
                        "severity": "warning",
                        "message": (
                            f"{party} knows {fact!r} here but did not at the end of the "
                            "previous scene, and no reveal in this scene accounts for it — "
                            "either stage the moment they learn it or declare the reveal"
                        ),
                    }
                )

            for fact in sorted(set(axes.get("believes_false") or []) & known):
                flags.append(
                    {
                        "code": "believes_what_they_know",
                        "scene_id": scene_id,
                        "severity": "warning",
                        "message": (
                            f"{party} both knows and falsely believes {fact!r}; a character "
                            "cannot hold and doubt the same fact in one moment"
                        ),
                    }
                )

        previous = {
            party: set(axes.get("knows") or [])
            for party, axes in (entry.get("state") or {}).items()
        }

    if ledger:
        final = ledger[-1].get("state") or {}
        held_by_anyone = {
            fact for axes in final.values() for fact in (axes.get("knows") or [])
        }
        reader_holds = set((final.get(READER) or {}).get("knows") or [])
        for fact in sorted(held_by_anyone - reader_holds - revealed_anywhere):
            flags.append(
                {
                    "code": "fact_never_reaches_the_reader",
                    "scene_id": planted.get(fact, ""),
                    "severity": "info",
                    "message": (
                        f"{fact!r} is held inside the story but the reader never gets it — "
                        "a plant with no payoff, unless it is deliberately withheld"
                    ),
                }
            )

    return flags


def knowledge_summary(ledger: list[dict[str, Any]]) -> dict[str, Any]:
    """Report-shaped view: how much information moves, and where irony sits."""
    if not ledger:
        return {}
    final = ledger[-1].get("state") or {}
    return {
        "parties": sorted(final.keys()),
        "facts_in_play": sorted(
            {fact for axes in final.values() for fact in (axes.get("knows") or [])}
        ),
        "irony_by_scene": [
            {"scene_id": entry["scene_id"], "gaps": gaps}
            for entry in ledger
            if (gaps := irony_at(entry))
        ],
    }
