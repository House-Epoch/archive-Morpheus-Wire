"""Update vault generators after P10 (state_tracker removed, 29 agents)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAULT = ROOT / "scripts" / "vault"


def patch_index() -> None:
    p = VAULT / "build_index.py"
    t = p.read_text(encoding="utf-8")
    t = t.replace(
        'for name in ("blocking_agent", "atmosphere_agent", "sfx_agent", "state_tracker_agent"):',
        'for name in ("blocking_agent", "atmosphere_agent", "sfx_agent"):',
    )
    t = t.replace(
        "**One lens runs chained.** `runs_chained` is derived from `chunk_handoff`, never declared\n"
        "beside it, so a lens cannot be given a predecessor's answer and left running in parallel with\n"
        "the call that produces it.",
        "**P10:** no wave-7 lens is chained. `state_tracker_agent` was removed; appearance continuity\n"
        "is a graph walk (`applies_over` → `chr_`). `runs_chained` remains derived from `chunk_handoff`\n"
        "for any future handoff that needs it. Blocking still gets a boundary-frame handoff (already\n"
        "in the store from wave 6 / panel wave 5 — not a predecessor call).",
    )
    t = t.replace(
        "Field ownership answers **who may write**. The handoff answers **when they may run**. They are\n"
        "separate axes, and wave 7 was once written as though the first had settled the second — three\n"
        "of its four role prompts then promised material the runner could not hand them.",
        "Field ownership answers **who may write**. The handoff answers **when they may run**. Wave 7\n"
        "now has three parallel patch lenses only (blocking · atmosphere · sfx).",
    )
    p.write_text(t, encoding="utf-8")
    print("build_index.py")


def patch_payload() -> None:
    p = VAULT / "build_payload_note.py"
    t = p.read_text(encoding="utf-8")
    t = t.replace(
        '_EXPECT = {"spec": 30, "notes": 31, "wave1": 5}',
        '_EXPECT = {"spec": 29, "notes": 30, "wave1": 5}',
    )
    t = t.replace("thirty-one", "thirty")
    # careful count language — leave imperfect prose for now if mixed
    t = t.replace(
        'for lens in ("blocking_agent", "atmosphere_agent", "sfx_agent", "state_tracker_agent"):',
        'for lens in ("blocking_agent", "atmosphere_agent", "sfx_agent"):',
    )
    p.write_text(t, encoding="utf-8")
    print("build_payload_note.py")


def patch_w7() -> None:
    p = VAULT / "build_w7_notes.py"
    t = p.read_text(encoding="utf-8")
    # drop from intro map if present
    t = re.sub(
        r'\n\s*"state_tracker_agent":\s*(?:"[^"]*"|"""[\s\S]*?""")\s*,?',
        "\n",
        t,
        count=1,
    )
    # remove NOTES["state_tracker_agent"] = wave7_note(...)
    m = re.search(
        r'\nNOTES\["state_tracker_agent"\] = wave7_note\([\s\S]*?\n\)\n',
        t,
    )
    if m:
        t = t[: m.start()] + "\n" + t[m.end() :]
        print("  removed NOTES state_tracker block")
    else:
        print("  WARN: NOTES state_tracker block not found")
    t = t.replace(', "state_tracker_agent"', "")
    t = t.replace('"state_tracker_agent", ', "")
    # four -> three in common prose
    t = t.replace("four wave-7", "three wave-7")
    t = t.replace("four lenses", "three lenses")
    p.write_text(t, encoding="utf-8")
    print("build_w7_notes.py")


def patch_downstream_refs() -> None:
    """Soften remaining state_tracker links in generators to historical notes."""
    for name in (
        "build_notes.py",
        "build_notes_dlgx_35.py",
        "build_wave45_notes.py",
    ):
        p = VAULT / name
        t = p.read_text(encoding="utf-8")
        orig = t
        # Keep wiki links to historical note but mark retired
        t = t.replace(
            "[[prompts/state_tracker_agent|state_tracker_agent]]",
            "`state_tracker_agent` (retired P10)",
        )
        t = t.replace("state_tracker_agent at 7", "appearance walk via chr_ (P10)")
        t = t.replace("`state_tracker_agent` at 7", "the appearance walk (P10)")
        t = t.replace("state_tracker_agent at wave 7", "graph walk after P10")
        if t != orig:
            p.write_text(t, encoding="utf-8")
            print(f"{name} refs updated")
        else:
            print(f"{name} no changes")


def main() -> None:
    patch_index()
    patch_payload()
    patch_w7()
    patch_downstream_refs()
    print("done")


if __name__ == "__main__":
    main()
