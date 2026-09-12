"""Write-time structural checks on the three speech emits.

`dialogue_agent` (wave 2.5), `dlgx_agent` (wave 3.2) and `chrono_agent`
(wave 3) each carry hard rules in their emit contracts that, until 2026-09-01,
no code read back: the fifteen-word cap, `extent` inside the slice that was
handed over, no JSON `null` where the contract says omit the key, `ambient`
on an extra or crowd speaker, `rewords` pointing at a real tag, and every
`spk_` placed on exactly one happening. The live cost of not checking was a
film whose one quoted line was never spoken: Chrono put a bare `dlg_` on a
happening nothing cited, and `problems.json` said `[]`.

These functions **report**. They never edit, refuse or re-ask — the node is
already written verbatim by the time they run, exactly as the mechanical
layer's constraint requires. What they return lands in the call's
`problems.json` and in `run_report.json`, where a person or the gate reads it.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from storyatom.agents.roles import CID_KEY, NODES_KEY
from storyatom.store.query import registry

__all__ = [
    "PERFORMABLE_MODES",
    "WORD_CAP",
    "chrono_speech_problems",
    "dialogue_emit_problems",
    "dlgx_emit_problems",
    "speech_emit_problems",
]

WORD_CAP = 15
PERFORMABLE_MODES = frozenset({"quoted", "thought", "written", "sung"})
_ROW = re.compile(r"^r?(\d+)$")


def _words(text: Any) -> int:
    if not isinstance(text, str):
        return 0
    return len([w for w in text.split() if w.strip()])


def _row(value: Any) -> int | None:
    """`412`, `"412"`, `"r0412"` → 412. Anything else → None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        match = _ROW.match(value.strip())
        if match:
            return int(match.group(1))
    return None


def _extent(value: Any) -> tuple[int, int] | None:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lo, hi = _row(value[0]), _row(value[1])
        if lo is not None and hi is not None:
            return lo, hi
    if isinstance(value, dict):
        lo, hi = _row(value.get("r_from")), _row(value.get("r_to"))
        if lo is not None and hi is not None:
            return lo, hi
    return None


def _nodes(raw: Any) -> list[tuple[int, dict]]:
    nodes = raw.get(NODES_KEY) if isinstance(raw, dict) else None
    if not isinstance(nodes, list):
        return []
    return [(i, n) for i, n in enumerate(nodes) if isinstance(n, dict)]


def _label(node: dict, index: int) -> str:
    cid = node.get(CID_KEY)
    return cid if isinstance(cid, str) and cid.strip() else f"nodes[{index}]"


def _null_keys(node: dict) -> list[str]:
    return sorted(k for k, v in node.items() if v is None)


# --------------------------------------------------------------------------- #
# dialogue_agent · wave 2.5
# --------------------------------------------------------------------------- #

def dialogue_emit_problems(raw: Any, *, call: str = "", source_last_row: int | None = None) -> list[str]:
    """Validate one whole-source extraction; legacy call labels are audit only."""
    problems: list[str] = []
    rows = (1, source_last_row) if source_last_row is not None else None
    for index, node in _nodes(raw):
        label = _label(node, index)
        mode = node.get("mode")
        nulls = _null_keys(node)
        if nulls:
            problems.append(
                f"{label}: emits JSON null for {', '.join(nulls)}; the contract says omit the key"
            )
        extent = _extent(node.get("extent"))
        if node.get("extent") is not None and extent is None:
            problems.append(f"{label}: `extent` {node.get('extent')!r} is not a row range")
        elif extent is not None:
            lo, hi = extent
            if lo > hi:
                problems.append(f"{label}: `extent` [{lo}, {hi}] runs backwards")
            elif rows is not None and (lo < rows[0] or hi > rows[1]):
                problems.append(
                    f"{label}: `extent` [{lo}, {hi}] lies outside the source "
                    f"r{rows[0]:04d}-r{rows[1]:04d} this call was handed; the "
                    "coordinate is not from the source it read"
                )
        if "speaker" in node and node.get("speaker") is None:
            problems.append(f"{label}: `speaker` is null; omit the key on unnamed narration")

    coverage = raw.get("coverage") if isinstance(raw, dict) else None
    if not isinstance(coverage, dict):
        problems.append(
            "envelope has no `coverage` object; the sweep attestation "
            "(last_row_examined, source_last_row, silent[]) is missing"
        )
    else:
        examined = _row(coverage.get("last_row_examined"))
        if examined is None:
            problems.append("coverage.last_row_examined is not a row")
        elif rows is not None and examined != rows[1]:
            problems.append(
                f"coverage.last_row_examined is r{examined:04d}; the source ends at "
                f"r{rows[1]:04d} — the sweep did not attest to the rows it was handed"
            )
        if _row(coverage.get("source_last_row")) is None:
            problems.append("coverage.source_last_row is not a row")
        if not isinstance(coverage.get("silent"), list):
            problems.append("coverage.silent must be a list (empty when nothing was silent)")
    return [f"dialogue_agent: {p}" for p in problems]


# --------------------------------------------------------------------------- #
# dlgx_agent · wave 3.2
# --------------------------------------------------------------------------- #

def dlgx_emit_problems(raw: Any, store: Any, *, scope: str | None = None) -> list[str]:
    """Authored dialogue: bounded words, honest speakers, resolvable pointers."""
    problems: list[str] = []
    known_speech = {
        node.cid for node in registry(store, "spk_", scope=scope)
    } | {node.cid for node in registry(store, "dlg_", scope=scope)}
    known_chr = {node.cid for node in registry(store, "chr_", scope=scope)}
    for index, node in _nodes(raw):
        label = _label(node, index)
        count = _words(node.get("text"))
        if count > WORD_CAP:
            problems.append(
                f"{label}: `text` is {count} words; the cap is {WORD_CAP} — split across dlgx_ rows"
            )
        speaker = node.get("speaker")
        if isinstance(speaker, str) and speaker.startswith(("xtr_", "crd_")):
            if node.get("ambient") is not True:
                problems.append(
                    f"{label}: speaker {speaker} is an extra or crowd and `ambient` is not true"
                )
        chr_id = node.get("chr_id")
        cid = node.get(CID_KEY)
        if isinstance(chr_id, str) and chr_id:
            if known_chr and chr_id not in known_chr:
                problems.append(f"{label}: chr_id {chr_id} is not a happening in the store")
            if isinstance(cid, str) and not cid.startswith(f"dlgx_{chr_id}_"):
                problems.append(
                    f"{label}: cid does not carry its owner — expected dlgx_{chr_id}_<nnnn>"
                )
        else:
            problems.append(f"{label}: has no `chr_id`")
        rewords = node.get("rewords")
        if rewords is not None:
            if not isinstance(rewords, str) or not rewords.startswith(("spk_", "dlg_")):
                problems.append(f"{label}: `rewords` {rewords!r} is not a speech tag id")
            elif known_speech and rewords not in known_speech:
                problems.append(f"{label}: `rewords` {rewords} names a tag the store does not hold")
    return [f"dlgx_agent: {p}" for p in problems]


# --------------------------------------------------------------------------- #
# chrono_agent · wave 3
# --------------------------------------------------------------------------- #

def chrono_speech_problems(raw: Any, store: Any, *, scope: str | None = None,
                           counts: dict[str, int] | None = None) -> list[str]:
    """Every `spk_` on exactly one happening; one tag per happening; no bare `dlg_`.

    The rule is stated in the chrono emit and repeated in the ask. This reads the
    answer back against the speech-tag registry the call was handed.
    """
    problems: list[str] = []
    expected = [node.cid for node in registry(store, "spk_", scope=scope)]
    placed: Counter[str] = Counter()
    malformed: set[int] = set()
    speech_bearing = bare_count = invalid_references = 0
    for index, node in _nodes(raw):
        label = _label(node, index)
        dialogue = node.get("dialogue")
        if dialogue is None:
            continue
        if not isinstance(dialogue, list):
            malformed.add(index)
            problems.append(f"{label}: `dialogue` is not a list")
            continue
        for tag in dialogue:
            if not isinstance(tag, str) or not tag.startswith(("spk_", "dlg_")):
                invalid_references += 1
                malformed.add(index)
                problems.append(f"{label}: malformed speech claim {tag!r}")
        tags = [t for t in dialogue if isinstance(t, str) and t.strip()]
        bare = [t for t in tags if t.startswith("dlg_")]
        bare_count += len(bare)
        for tag in bare:
            malformed.add(index)
            problems.append(
                f"{label}: `dialogue[]` holds bare {tag}; a happening holds spk_ speech "
                "tags, never the parent dlg_ — nothing downstream will speak it"
            )
        speech = [t for t in tags if t.startswith("spk_")]
        if speech:
            if label.startswith('chr_'):
                speech_bearing += 1
            else:
                malformed.add(index)
                problems.append(f"{label}: speech claims require a chr_ temporal unit")
        if len(speech) > 1:
            malformed.add(index)
            problems.append(
                f"{label}: holds {len(speech)} speech tags ({', '.join(speech)}); each "
                "spk_ is its own dedicated happening"
            )
        for tag in speech:
            placed[tag] += 1
    if expected:
        for tag in expected:
            if placed[tag] == 0:
                problems.append(f"{tag} is placed on no happening; the line will never be spoken")
            elif placed[tag] > 1:
                problems.append(f"{tag} is placed on {placed[tag]} happenings; it must occur exactly once")
    known = set(expected)
    for tag in placed:
        if tag not in known:
            problems.append(f"{tag} is placed but is not in the speech-tag registry")
    if counts is not None:
        counts.update(expected=len(expected), unclaimed=sum(placed[tag] == 0 for tag in expected),
                      claimed=sum(placed[tag] > 0 for tag in expected),
                      speech_bearing_happenings=speech_bearing, illegal_bare_dialogue=bare_count,
                      invalid_speech_references=invalid_references + len(set(placed) - known),
                      multiply_claimed=sum(placed[tag] > 1 for tag in expected),
                      malformed_happenings=len(malformed), unknown_claims=len(set(placed) - known))
    return [f"chrono_agent: {p}" for p in problems]


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #

def speech_emit_problems(
    agent: str,
    raw: Any,
    *,
    store: Any,
    scope: str | None = None,
    call: str = "",
) -> list[str]:
    """Route one call's parsed answer to the check for its agent, or nothing."""
    if agent == "dialogue_agent":
        source_last_row = None
        from pathlib import Path
        import json
        if hasattr(store, 'path'):
            base = Path(store.path).parent / 'source'
            grids = [p for p in (base / 'grid.json', base / 'source_grid.json') if p.is_file()]
            if len(grids) == 1:
                source_last_row = len(json.loads(grids[0].read_text(encoding='utf-8'))['rows'])
        return dialogue_emit_problems(raw, call=call, source_last_row=source_last_row)
    if agent == "dlgx_agent":
        return dlgx_emit_problems(raw, store, scope=scope)
    if agent == "chrono_agent":
        return chrono_speech_problems(raw, store, scope=scope)
    return []
