"""Add beat-level staging + derived frame geometry to Story Atom.mmap.

Northstar change: cast POSITION is authored once per beat (staging placements);
the frame owns only the CAMERA (camera facing direction, already first-class).
Screen position and facing-to-lens are DERIVED from the two, never authored per frame.

Builds on the six-direction views + camera_facing_direction edge already shipped —
this script adds only what is missing on top of them.
"""

from __future__ import annotations

import base64
import os
import shutil
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

AP = "{http://schemas.mindjet.com/MindManager/Application/2003}"
ET.register_namespace("ap", "http://schemas.mindjet.com/MindManager/Application/2003")
ET.register_namespace("cor", "http://schemas.mindjet.com/MindManager/Core/2003")
ET.register_namespace("pri", "http://schemas.mindjet.com/MindManager/Primitive/2003")
ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")

# Map-wide text style — every existing topic is Arial 10 / ff000000
FONT_NAME = "Arial"
FONT_SIZE = "10"
FONT_COLOR = "ff000000"

# Review highlight for topics this script adds (ARGB) — light red fill.
# Set to None to add topics with the inherited transparent fill instead.
HIGHLIGHT_FILL = "ffffc7c7"


def text_of(topic: ET.Element) -> str:
    t = topic.find(f"{AP}Text")
    return (t.get("PlainText") or "").strip() if t is not None else ""


def set_text(topic: ET.Element, plain: str) -> None:
    """Set PlainText and re-span the FontRange so the whole string keeps Arial 10.

    MindManager stores FontRange as an inclusive char span (From=0, To=len-1).
    A cloned template carries the template's span, so any text past that index
    would fall back to the default face/size — re-span it here.
    """
    t = topic.find(f"{AP}Text")
    if t is None:
        t = ET.SubElement(topic, f"{AP}Text")
    t.set("PlainText", plain)

    ranges = t.findall(f"{AP}FontRange")
    for extra in ranges[1:]:
        t.remove(extra)
    fr = ranges[0] if ranges else ET.SubElement(t, f"{AP}FontRange")
    fr.set("From", "0")
    fr.set("To", str(max(len(plain) - 1, 0)))
    fr.set("Size", FONT_SIZE)
    fr.set("Name", FONT_NAME)
    fr.set("Color", FONT_COLOR)


def set_fill(topic: ET.Element, argb: str | None) -> None:
    """Fill a topic without disturbing its cloned LineColor."""
    if not argb:
        return
    color = topic.find(f"{AP}Color")
    if color is None:
        color = ET.SubElement(topic, f"{AP}Color")
        color.set("LineColor", "ff5064ff")
    color.set("FillColor", argb)


def children(topic: ET.Element) -> list[ET.Element]:
    st = topic.find(f"{AP}SubTopics")
    return list(st.findall(f"{AP}Topic")) if st is not None else []


def subtopics_el(topic: ET.Element) -> ET.Element:
    st = topic.find(f"{AP}SubTopics")
    if st is None:
        st = ET.SubElement(topic, f"{AP}SubTopics")
    return st


def make_topic(plain: str, template: ET.Element | None = None) -> ET.Element:
    if template is not None:
        topic = ET.fromstring(ET.tostring(template, encoding="utf-8"))
        st = topic.find(f"{AP}SubTopics")
        if st is not None:
            topic.remove(st)
        set_text(topic, plain)
        topic.set("OId", base64.b64encode(os.urandom(12)).decode("ascii"))
        set_fill(topic, HIGHLIGHT_FILL)
        return topic
    topic = ET.Element(f"{AP}Topic")
    topic.set("OId", base64.b64encode(os.urandom(12)).decode("ascii"))
    ET.SubElement(topic, f"{AP}Text")
    set_text(topic, plain)
    set_fill(topic, HIGHLIGHT_FILL)
    return topic


def prepend_child(parent: ET.Element, plain: str, template: ET.Element | None = None) -> ET.Element:
    st = subtopics_el(parent)
    existing = list(st.findall(f"{AP}Topic"))
    for e in existing:
        st.remove(e)
    t = make_topic(plain, template=template)
    st.append(t)
    for e in existing:
        st.append(e)
    return t


def add_child(parent: ET.Element, plain: str, template: ET.Element | None = None) -> ET.Element:
    st = subtopics_el(parent)
    t = make_topic(plain, template=template)
    st.append(t)
    return t


def add_tree(parent: ET.Element, spec, template: ET.Element | None = None) -> None:
    """spec: list of plain strings or (text, [nested spec]) tuples."""
    for item in spec:
        if isinstance(item, str):
            add_child(parent, item, template=template)
            continue
        label, kids = item
        node = add_child(parent, label, template=template)
        if kids:
            add_tree(node, kids, template=template)


def has_note(parent: ET.Element, needle: str) -> bool:
    n = needle.lower()
    for c in children(parent):
        if n in text_of(c).lower():
            return True
        for c2 in children(c):
            if n in text_of(c2).lower():
                return True
    return False


def find_paths(topic: ET.Element, path: list[str] | None = None):
    path = path or []
    cur = path + [text_of(topic)]
    yield cur, topic
    for c in children(topic):
        yield from find_paths(c, cur)


def leaf_template(root: ET.Element) -> ET.Element:
    for _p, t in find_paths(root):
        if not children(t):
            return t
    return root


def child_named(topic: ET.Element, name: str) -> ET.Element | None:
    for c in children(topic):
        if text_of(c) == name:
            return c
    return None


# ---------------------------------------------------------------- content ---

STAGING_SPEC = [
    (
        "staging",
        [
            "NORTHSTAR staging: cast position is authored ONCE per beat — frames inherit it and never re-author it",
            "a placement holds for every event in the beat unless a transition moves it — the camera moving is not the cast moving",
            "sub_location_id",
            (
                "placements[]",
                [
                    "{ cast_id, age_id, state_id, sector, depth_ring, facing, pose, in_room }",
                    "sector = which of the six directions they stand in from the sub_location centre — same six-direction enum as the views",
                    "facing = which of the six directions they look toward — same enum as camera facing direction",
                    "depth_ring: near | mid | far — distance from the sub_location centre, not from the lens",
                    "in_room is not in_shot — in_shot is derived per frame from the camera",
                ],
            ),
            (
                "transitions[]",
                [
                    "{ during_event_id | after_event_id, cast_id, to_sector, to_depth_ring, reason }",
                    "the only legal way a placement changes inside a beat — an unexplained move is a validation error",
                    "movement that IS the event uses during_event_id so its frames can sit at either end",
                ],
            ),
        ],
    ),
]

DERIVED_SPEC = [
    (
        "derived by staging resolver (script-only, no LLM)",
        [
            "placement (sector, depth_ring) is a polar coordinate — resolve subject and lens to x/y, bearings by atan2",
            "camera.position_sector optional; unset = lens stands opposite its facing outside the far ring, looking back across the space",
            "a lens at the sub_location CENTRE can never frame two subjects in opposite sectors — that is why position is separate from facing",
            "screen_position: bearing from lens to subject, against where the lens points → centre | screen left/right | off frame | behind camera",
            "facing_to_lens: cast facing against the line back to the lens → front | three-quarter | profile | back",
            "in_shot: that bearing inside the lens angle; distance_from_lens gives depth order",
            (
                "resolver ops (order, per frame)",
                [
                    "1. take the beat placement for this cast, apply any transition up to this event",
                    "2. placement (sector, depth_ring) → x/y from the sub_location centre",
                    "3. lens → x/y from camera.position_sector, else opposite camera facing outside the far ring",
                    "4. bearing lens→subject by atan2, then relative to where the lens points",
                    "5. screen_position + in_shot from the lens angle (focal_length); distance_from_lens for depth order",
                    "6. facing_to_lens = cast facing against the line back to the lens",
                    "7. overwrite visible.cast_age_state position; mirror into entities_visible",
                    "8. eyeline check across the cast that are in shot",
                ],
            ),
            (
                "continuity flags",
                [
                    "180° axis: consecutive frames keep the camera on one side of the two-subject axis unless cross_axis is set",
                    "eyeline: if A faces B, the two must resolve to opposing screen sides",
                ],
            ),
        ],
    ),
]


BEAT_INPUT_SPEC = [
    (
        "enriched location views (entities.json → locations)",
        [
            "the six directional views for every sub_location this scene touches — Phase 3 output, sliced by the scene's location edges",
            "Phase 1 gives sub_location id + name only; without the enrich slice the Beat Agent assigns space blind",
            "slice to the sub_locations the scene edges — not every sub_location of every edged location",
        ],
    ),
]

FRAME_INPUT_SPEC = [
    (
        "beat staging preview (if_camera_faces)",
        [
            "camera facing is the frame's own choice, so screen position cannot be resolved before the call",
            "the pipeline resolves the placements against ALL SIX facings up front and ships the table",
            "the model picks camera.facing_direction, then describes that row — no mod-6 arithmetic in prose",
            "rows carry screen_position + facing_to_lens + in_shot per cast; the assumed focal length is declared",
        ],
    ),
]

PROMPT_DELTAS: dict[str, list] = {
    "beat_agent.md": [
        (
            "DIRECTIVE DELTA (staging): author staging once per beat",
            [
                "emit staging { sub_location_id, placements[], transitions[] } on every beat",
                "placement sector + facing use the same six-direction enum as the sub_location views",
                "do not restate position per event — frames inherit the beat placement",
                "movement inside a beat MUST be a transition carrying a reason; movement that IS the event uses during_event_id",
            ],
        ),
    ],
    "frame_agent.md": [
        (
            "DIRECTIVE DELTA (staging): stop authoring cast position",
            [
                "visible.cast_age_state keeps cast/age/state + action + interaction_with + appearance_note",
                "position depth / facing / pose move to pipeline-filled — inherited from the beat staging placement",
                "camera facing direction stays authored — it is the frame's only spatial decision",
                "shot prose DESCRIBES the resolved staging; it does not invent new blocking",
            ],
        ),
    ],
    "location_prompt.md": [
        (
            "DIRECTIVE DELTA (staging): name persistent fixtures in every view",
            [
                "fixtures are what beats place cast against — keep them consistent across the six views of one sub_location",
                "a fixture named in northeast_view must not contradict the same fixture in north_view",
            ],
        ),
    ],
    "output_mandate.md": [
        "TERM COLLISION: prose sense of 'staging detail' now clashes with the staging node on the beat — rename the prose sense",
    ],
}


def process(doc: Path) -> None:
    tree = ET.parse(doc)
    one = tree.getroot().find(f".//{AP}OneTopic/{AP}Topic")
    template = leaf_template(one)
    touched: list[str] = []

    for path, topic in find_paths(one):
        last = path[-1]

        # 1. Pipeline-wide contract line, beside the existing ID contract note
        if last == "Agent Pipeline" and not has_note(topic, "NORTHSTAR staging contract"):
            n = prepend_child(
                topic,
                "NORTHSTAR staging contract: cast POSITION lives on the beat (staging placements); the frame owns "
                "only the CAMERA (camera facing direction) — screen position and facing-to-lens are DERIVED, never authored per frame",
                template=template,
            )
            add_child(
                n,
                "Phase 5 authors staging once per beat; Phase 6 authors camera facing direction + shot prose only",
                template=template,
            )
            add_child(
                n,
                "Package/coalesce runs the staging resolver — screen position, facing-to-lens and in_shot are computed, not modelled",
                template=template,
            )
            touched.append("Agent Pipeline staging contract")

        # 2. Beat nodes (Schema Graph + Phase 5 + prompts mirror) gain staging
        if last == "beats" and not has_note(topic, "staging"):
            fields = child_named(topic, "fields")
            if fields is not None and not has_note(fields, "staging"):
                add_tree(fields, STAGING_SPEC, template=template)
                touched.append(f"beats staging ({'schema' if 'Schema Graph' in path else 'phase 5'})")

        # 3. Beat Agent wire line
        if last == "beat_graph_example.json" and not has_note(topic, "staging"):
            add_child(
                topic,
                "Wire: each beat carries staging { sub_location_id, placements[], transitions[] } — blocking authored once per beat",
                template=template,
            )
            touched.append("beat_graph_example wire")

        # 4. Schema Graph frames — derived block + note on the authored position fields
        if last == "frames" and "Schema Graph" in path:
            fields = child_named(topic, "fields")
            if fields is not None and not has_note(fields, "derived by staging resolver"):
                add_tree(fields, DERIVED_SPEC, template=template)
                touched.append("Schema frames derived block")
            visible = child_named(fields, "visible cas_age_state") if fields is not None else None
            if visible is not None and not has_note(visible, "resolve from the beat staging"):
                prepend_child(
                    visible,
                    "depth / facing / pose resolve from the beat staging placement — the frame does not re-author them",
                    template=template,
                )
                touched.append("Schema frames visible note")

        # 5. Phase 6 deterministic mapping gains the staging-derived fields
        if last.startswith("deterministic mapping of additional") and not has_note(topic, "staging resolver"):
            add_child(
                topic,
                "beat staging placement (cast position is inherited from the beat, never re-authored per frame)",
                template=template,
            )
            add_tree(topic, DERIVED_SPEC, template=template)
            touched.append("Phase 6 deterministic mapping")

        # 6. Phase 6 output wire note
        if last.startswith("Phase 6 wire (per event visual)") and not has_note(topic, "cast position comes from beat staging"):
            add_child(
                topic,
                "Frame Agent authors camera facing direction + shot prose only — cast position comes from beat staging; "
                "screen position and facing-to-lens are derived by the resolver",
                template=template,
            )
            touched.append("Phase 6 wire note")

        # 7. Phase 5 Beat Agent input gains the enriched location slice
        if last == "input" and "Phase 5" in path and "Beat Agent" in path:
            if not has_note(topic, "enriched location views"):
                add_tree(topic, BEAT_INPUT_SPEC, template=template)
                touched.append("Phase 5 input enriched views")

        # 7b. Phase 6 Frame Agent input gains the precomputed facing table
        if last == "input" and "Phase 6" in path and "Frame Agent" in path:
            if not has_note(topic, "if_camera_faces"):
                add_tree(topic, FRAME_INPUT_SPEC, template=template)
                touched.append("Phase 6 input staging preview")

        # 8. Frames inherit position from the beat staging placement
        if last == "inherits parent" and "frames" in path:
            if not has_note(topic, "position"):
                add_child(
                    topic,
                    "position: depth / facing / pose — inherited from the beat staging placement, not authored on the frame",
                    template=template,
                )
                touched.append("frames inherits position")

        # 9. Prompt-file directive deltas mirrored under the prompts branch
        if len(path) > 1 and path[1] == "prompts" and last in PROMPT_DELTAS:
            spec = PROMPT_DELTAS[last]
            marker = spec[0][0] if isinstance(spec[0], tuple) else spec[0]
            if not has_note(topic, marker[:40].lower()):
                add_tree(topic, spec, template=template)
                touched.append(f"prompt delta: {last}")

    tree.write(doc, encoding="UTF-8", xml_declaration=True)
    for t in touched:
        print("+", t)
    if not touched:
        print("no changes (already applied)")


def main() -> None:
    import argparse
    import sys
    from pathlib import Path as _Path

    sys.path.insert(0, str(_Path(__file__).resolve().parent))
    from mmap_paths import add_mmap_path_args, pack_mmap, resolve_mmap_paths, temp_extract_dir

    parser = argparse.ArgumentParser(
        description="Add beat staging + derived frame geometry to Story Atom.mmap"
    )
    add_mmap_path_args(parser)
    parser.add_argument(
        "--source",
        choices=["workspace", "downloads"],
        default="workspace",
        help="Which map to read as the base. Defaults to workspace (git-tracked, current).",
    )
    args = parser.parse_args()
    downloads, workspace = resolve_mmap_paths(args.downloads, args.workspace)
    src = workspace if args.source == "workspace" else downloads
    if not src.is_file():
        raise SystemExit(f"Source map not found: {src}")
    print("Source:", src)
    tmp = temp_extract_dir("story_atom_mmap_beat_staging")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(src, "r") as zf:
        zf.extractall(tmp)
    process(tmp / "Document.xml")
    pack_mmap(tmp, downloads, original_mmap=src)
    pack_mmap(tmp, workspace, original_mmap=src)
    print("Wrote", downloads)
    print("Wrote", workspace)


if __name__ == "__main__":
    main()
