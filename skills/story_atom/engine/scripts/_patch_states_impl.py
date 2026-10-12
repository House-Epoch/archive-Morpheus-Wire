"""Patch cast/states roles and examples for states redesign."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def patch_cast_role() -> None:
    path = ROOT / "agent_prompts" / "roles" / "cast_agent.md"
    text = path.read_text(encoding="utf-8")

    # Featured cast table row - appearances column
    text = text.replace(
        "| **featured cast** | `cast_` `age_` | as many as the source shows | many — named here, written by states_agent | yes, and the story turns on it | yes — arc_agent, one call each |",
        "| **featured cast** | `cast_` `age_` | as many as the source shows | **none — states_agent discovers dress after chrono** | yes, and the story turns on it | yes — arc_agent, one call each |",
    )

    # Remove states[] from emit table
    text = text.replace(
        "| `states[]` | the **names and causes** only — embedded values, not ids and not nodes. See below |\n",
        "",
    )

    # Replace the long states[] section with body-only boundary
    start = text.find("### `states[]` — a difference in physical appearance, and nothing else")
    if start >= 0:
        # next ## after this section - find "### " or "## " that is next major
        end_markers = [
            "\n### `pitch`",
            "\n### Pitch",
            "\n## How you will go wrong",
            "\n### Voice",
            "\n## What you must not",
            "\n### The ages",
        ]
        end = -1
        for m in end_markers:
            i = text.find(m, start + 10)
            if i >= 0 and (end < 0 or i < end):
                end = i
        if end < 0:
            # fallback: next \n## 
            i = text.find("\n## ", start + 10)
            end = i if i >= 0 else start
        if end > start:
            replacement = """### Appearances — not yours

**You do not declare wardrobe, occasion dress, or condition states.** Those are
discovered by `states_agent` at wave 3.5 from source + culture + faction + the
`chr_` index (lane-aware ranges). You own the **body** that a reference image may
later replace; if you bake coat/wetness/ceremony kit into cast, you fight that handoff.

Name people and ages only. Do not emit `states[]`. Do not mint `state_`.

"""
            text = text[:start] + replacement + text[end:].lstrip("\n")
            print("replaced states[] section")
        else:
            print("WARN: could not find end of states[] section")
    else:
        print("WARN: states[] section not found")

    # Fix reference image paragraph
    text = text.replace(
        "Your `states[]` is the list the story causes, and a picture is not one of the causes. Name every appearance the source puts the person into, whether or not the photograph shows it, and dress the run consistently with the picture rather than copying it. This does not license padding — `A state with no cause is not a state` still governs, and the warning here is that a photograph makes the list too **short**, not that a short list should be filled.",
        "A photograph fixes permanent look — the `age_` and colouring — not every occasion "
        "the story will put them in. Do not invent a wardrobe list from the photo. "
        "`states_agent` will discover dress after chrono; you only describe the body.",
    )

    text = text.replace(
        "An `age_` carries height, build, permanent marks, what does not change within the stage. It does not carry wardrobe, condition, mood or injury — those are appearances, named here and authored by states_agent.",
        "An `age_` carries height, build, permanent marks, what does not change within the stage. It does not carry wardrobe, condition, mood or injury — those are appearances **discovered and authored by states_agent** after chrono, never listed on cast.",
    )

    text = text.replace(
        "- ❌ write a wardrobe, the condition a moment leaves someone in, or a `state_` id — that is states_agent. It writes what is **on** a person and what happened to their surface; the body itself is yours and it is not written twice",
        "- ❌ write a wardrobe, occasion list, condition, or `state_` id — that is states_agent after chrono. The body itself is yours and it is not written twice",
    )

    path.write_text(text, encoding="utf-8")
    print("cast_agent.md updated")


def patch_cast_example() -> None:
    path = ROOT / "agent_prompts" / "examples" / "cast_agent.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for node in data.get("nodes") or []:
        if "states" in node:
            del node["states"]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("cast_agent.json: removed states")


def patch_states_example() -> None:
    path = ROOT / "agent_prompts" / "examples" / "states_agent.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for node in data.get("nodes") or []:
        node.setdefault("kind", "wardrobe")
        # ensure applies from cause if missing
        if "applies" not in node:
            import re

            applies = re.findall(r"chr_\d+", str(node.get("cause") or ""))
            node["applies"] = applies
        node.setdefault("lane", "lane_1")
        # edges for applies
        edges = node.get("edges") or []
        for cid in node.get("applies") or []:
            if not any(e.get("to") == cid for e in edges if isinstance(e, dict)):
                edges.append({"to": cid, "type": "applies_over"})
        node["edges"] = edges
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("states_agent.json: kind/applies/lane")


def patch_arc_role_snippet() -> None:
    path = ROOT / "agent_prompts" / "roles" / "arc_agent.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    old = "The appearances you point at in `states_crossed[]` are the ones `cast_agent` declared at wave 2"
    new = "The appearances you point at in `states_crossed[]` are the ones `states_agent` authored at wave 3.5"
    if old in text:
        text = text.replace(old, new)
        # also fix constructible from cast names
        text = text.replace(
            "Cite only names cast declared, and never author, amend or invent one.",
            "Cite only `state_` ids (or names) that exist in the states registry after 3.5; never invent one.",
        )
        path.write_text(text, encoding="utf-8")
        print("arc_agent.md updated")
    else:
        print("arc_agent: snippet already updated or missing")


def main() -> None:
    patch_cast_role()
    patch_cast_example()
    patch_states_example()
    patch_arc_role_snippet()
    print("done")


if __name__ == "__main__":
    main()
