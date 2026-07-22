"""Story Atom.mmap northstar pass: wire format vs DAG owns for all phases.

Follows the same dual-branch pattern used for world.json:
  - Phase N wire format (agent file keys)
  - Coalesced DAG after package (Schema Graph owns / trickle)

Also reinforces cast → age → state, location Phase 1 vs 3, and example notes.
Idempotent where possible (skips if marker notes already present).
"""

from __future__ import annotations

import base64
import os
import shutil
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

AP = "{http://schemas.mindjet.com/MindManager/Application/2003}"
for pref, uri in (
    ("ap", "http://schemas.mindjet.com/MindManager/Application/2003"),
    ("cor", "http://schemas.mindjet.com/MindManager/Core/2003"),
    ("pri", "http://schemas.mindjet.com/MindManager/Primitive/2003"),
    ("xsi", "http://www.w3.org/2001/XMLSchema-instance"),
):
    ET.register_namespace(pref, uri)


def text_of(topic: ET.Element) -> str:
    t = topic.find(f"{AP}Text")
    if t is None:
        return ""
    return (t.get("PlainText") or "").strip()


def set_text(topic: ET.Element, plain: str) -> None:
    t = topic.find(f"{AP}Text")
    if t is None:
        t = ET.SubElement(topic, f"{AP}Text")
    t.set("PlainText", plain)


def children(topic: ET.Element) -> list[ET.Element]:
    st = topic.find(f"{AP}SubTopics")
    if st is None:
        return []
    return list(st.findall(f"{AP}Topic"))


def subtopics_el(topic: ET.Element) -> ET.Element:
    st = topic.find(f"{AP}SubTopics")
    if st is None:
        st = ET.SubElement(topic, f"{AP}SubTopics")
    return st


def clear_children(topic: ET.Element) -> None:
    st = topic.find(f"{AP}SubTopics")
    if st is not None:
        for c in list(st):
            st.remove(c)


def make_topic(plain: str, template: ET.Element | None = None) -> ET.Element:
    if template is not None:
        topic = ET.fromstring(ET.tostring(template, encoding="utf-8"))
        st = topic.find(f"{AP}SubTopics")
        if st is not None:
            topic.remove(st)
        set_text(topic, plain)
        topic.set("OId", base64.b64encode(os.urandom(12)).decode("ascii"))
        return topic
    topic = ET.Element(f"{AP}Topic")
    topic.set("OId", base64.b64encode(os.urandom(12)).decode("ascii"))
    text = ET.SubElement(topic, f"{AP}Text")
    text.set("PlainText", plain)
    return topic


def add_child(parent: ET.Element, plain: str, template: ET.Element | None = None) -> ET.Element:
    st = subtopics_el(parent)
    t = make_topic(plain, template=template)
    st.append(t)
    return t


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


def move_all_children(src: ET.Element, dest: ET.Element) -> None:
    src_st = src.find(f"{AP}SubTopics")
    if src_st is None:
        return
    dest_st = subtopics_el(dest)
    for c in list(src_st.findall(f"{AP}Topic")):
        src_st.remove(c)
        dest_st.append(c)


# ---------------------------------------------------------------------------
# Global northstar rules
# ---------------------------------------------------------------------------

def fix_agent_pipeline_global(pipeline: ET.Element, template: ET.Element) -> None:
    if has_note(pipeline, "NORTHSTAR dual shape"):
        return
    n = prepend_child(
        pipeline,
        "NORTHSTAR dual shape (all phases): Schema Graph / owns / trickle = final DAG after package; Phase N output *.json = agent wire file only",
        template=template,
    )
    add_child(
        n,
        "Do not draw owns-as-JSON-children on a phase file unless that file truly nests that way",
        template=template,
    )
    add_child(
        n,
        "cast owns ages (cast_age); each age owns states; edges use cast_age_state {cast_id, age_id, state_id}",
        template=template,
    )
    add_child(
        n,
        "Phase 1 locations: name+id scaffolds only; Phase 3 Location Agent fills N/S/W/E views per sub_location",
        template=template,
    )


def fix_schema_graph_global(what: ET.Element, template: ET.Element) -> None:
    if has_note(what, "NORTHSTAR dual shape"):
        return
    n = prepend_child(
        what,
        "NORTHSTAR dual shape: this Schema Graph is the FINAL coalesced project_graph DAG hierarchy",
        template=template,
    )
    add_child(
        n,
        "Phase agent wire files (world.json, story.json, scenes.json, …) may use different root keys — see each Phase output branch",
        template=template,
    )
    add_child(
        n,
        "Package/coalesce attaches wire lists into this owns/trickle hierarchy",
        template=template,
    )


def fix_pahse3_typo(one: ET.Element) -> None:
    for path, topic in find_paths(one):
        if path[-1] == "Pahse 3":
            set_text(topic, "Phase 3")
            print("Fixed typo: Pahse 3 → Phase 3")


# ---------------------------------------------------------------------------
# Phase 2 story.json
# ---------------------------------------------------------------------------

def fix_story_json(story_json: ET.Element, template: ET.Element) -> None:
    if has_note(story_json, "Phase 2 wire format"):
        return
    # Preserve existing field children
    old_kids = children(story_json)
    clear_children(story_json)

    wire = add_child(story_json, "Phase 2 wire format (agent emits this JSON root)", template=template)
    add_child(
        wire,
        'BINDING: root object keys — NO wrapping "story" key — { logline, time_span, dialogue[], narratives[], key_events[], assumptions[] }',
        template=template,
    )
    add_child(
        wire,
        'Wrong: { "story": { "logline": "..." } }  → fields dropped',
        template=template,
    )
    add_child(
        wire,
        'Correct: { "logline": "...", "time_span": "...", "dialogue": [], "narratives": [] }',
        template=template,
    )
    fields = add_child(wire, "fields (wire root)", template=template)
    # reattach old content under wire fields, renaming slightly
    st = subtopics_el(fields)
    for c in old_kids:
        st.append(c)

    # ensure cast_age_state note on dialogue if present
    for c in children(fields):
        low = text_of(c).lower()
        if "dialogue" in low and not has_note(c, "cast_age_state"):
            add_child(
                c,
                "edge speakers via cast_age_state {cast_id, age_id, state_id|null} — state_id null until Phase 3",
                template=template,
            )
        if "narrative" in low and not has_note(c, "cast_age_state"):
            add_child(
                c,
                "narrative edges use cast_age_state (not bare cast) + props/locations/main_factions + dg/lr/sn/ds excerpts",
                template=template,
            )

    dag = add_child(
        story_json,
        "Coalesced DAG after package (Schema Graph: story owns Narratives → scenes…)",
        template=template,
    )
    add_child(dag, "project_graph.story holds the same fields; owns narratives as child nodes", template=template)
    add_child(dag, "Does not wrap wire output in an extra story key — coalesce maps flat story.json → graph.story", template=template)


# ---------------------------------------------------------------------------
# Phase 3 enrich
# ---------------------------------------------------------------------------

def fix_phase3_outputs(outputs: ET.Element, template: ET.Element) -> None:
    if has_note(outputs, "Phase 3 wire"):
        return
    n = prepend_child(
        outputs,
        "Phase 3 wire: per-entity JSON units (not a rewrite of nested world.json)",
        template=template,
    )
    add_child(
        n,
        "Cast unit: { cast_id, ages: [ { age_id, states: [ { id, label, wardrobe, physiological } ] } ] } — cast owns ages; age owns states",
        template=template,
    )
    add_child(
        n,
        "Location unit: per sub_location { location_id, zone, sub_location: { id, name, north_view, south_view, west_view, east_view } }",
        template=template,
    )
    add_child(
        n,
        "Prop unit: { prop_id, states: [ { id, label, appearance, operation, function } ] }",
        template=template,
    )
    add_child(
        n,
        "Aggregated file entities.json: { cast: {cast_id: …}, locations: {loc_id: …}, props: {prop_id: …} }",
        template=template,
    )
    add_child(
        n,
        "DAG: enrich attaches onto world-owned cast/locations/props — does not re-declare era/species bible",
        template=template,
    )
    add_child(
        n,
        "Cast ages: age_id MUST match Phase 1 world ages; only invent a default age if World ages list was empty",
        template=template,
    )


# ---------------------------------------------------------------------------
# Phase 4 scenes.json
# ---------------------------------------------------------------------------

def fix_scenes_json(scenes_json: ET.Element, template: ET.Element) -> None:
    if has_note(scenes_json, "Phase 4 wire format"):
        return
    old_kids = children(scenes_json)
    clear_children(scenes_json)

    wire = add_child(scenes_json, "Phase 4 wire format (agent emits this JSON root)", template=template)
    add_child(
        wire,
        'BINDING: root is scenes[] array — { "scenes": [ {…} ], "has_more", "assumptions" }',
        template=template,
    )
    add_child(
        wire,
        'Wrong: single bare scene object or fields hanging off scenes.json without scenes[]',
        template=template,
    )
    arr = add_child(wire, "scenes[] (each scene node)", template=template)
    st = subtopics_el(arr)
    for c in old_kids:
        st.append(c)
    # pointer notes
    for c in children(arr):
        low = text_of(c).lower()
        if "entities present" in low and not has_note(c, "cast_age_state"):
            add_child(
                c,
                "present cast via cast_age_state; props via prop_state; main_locations + sub_locations pointers",
                template=template,
            )

    add_child(wire, "has_more: true if continuation pass needed", template=template)

    dag = add_child(
        scenes_json,
        "Coalesced DAG after package (Schema Graph: narratives own scenes → beats → frames)",
        template=template,
    )
    add_child(dag, "each scene owns beats[]; package nests beat/frame trees under scenes", template=template)


# ---------------------------------------------------------------------------
# Phase 5 beats
# ---------------------------------------------------------------------------

def fix_beats_wire(beat_file: ET.Element, template: ET.Element) -> None:
    if has_note(beat_file, "Phase 5 wire"):
        return
    n = prepend_child(
        beat_file,
        "Phase 5 wire (per scene): { parent_scene_id, beats: [ { id, order, tension, time_of_day, dialogue_block, events[] } ], has_more }",
        template=template,
    )
    add_child(
        n,
        "events present cast via cast_age_state; props via prop_state; interior|exterior → sub_location",
        template=template,
    )
    add_child(
        n,
        "Coalesced DAG: scene owns beats owns events owns frames — package nests after all scenes",
        template=template,
    )


# ---------------------------------------------------------------------------
# Phase 6 frames hybrid
# ---------------------------------------------------------------------------

def fix_frame_output(output: ET.Element, template: ET.Element) -> None:
    if has_note(output, "Phase 6 wire"):
        return
    n = prepend_child(
        output,
        "Phase 6 wire (per event visual only): shot_description, visible.cast_age_state, visible.prop_state, camera",
        template=template,
    )
    add_child(
        n,
        "Pipeline maps deterministically from beat/event: dialogue_block, time_of_day, assigned sub_location — do not invent dialogue",
        template=template,
    )
    add_child(
        n,
        "visible cast uses cast_age_state (cast owns age owns state) + ground_depth, facing, pose, interaction_with",
        template=template,
    )
    add_child(
        n,
        "Coalesced DAG: event owns frames; frame inherits parent dialogue/space/time",
        template=template,
    )


# ---------------------------------------------------------------------------
# Locations Phase 1 vs 3
# ---------------------------------------------------------------------------

def fix_phase1_locations(loc_topic: ET.Element, template: ET.Element) -> None:
    if has_note(loc_topic, "name and id only") or has_note(loc_topic, "name+id"):
        # still add phase line if missing
        if not has_note(loc_topic, "Phase 1 locations"):
            prepend_child(
                loc_topic,
                "Phase 1 locations: scaffold sub_locations with name+id only — NO north/south/west/east views (Phase 3)",
                template=template,
            )
        return
    prepend_child(
        loc_topic,
        "Phase 1 locations: scaffold sub_locations with name+id only — NO north/south/west/east views (Phase 3)",
        template=template,
    )


def fix_schema_locations_views(loc_topic: ET.Element, template: ET.Element) -> None:
    """Under Schema Graph world owns locations — views are after enrich."""
    if has_note(loc_topic, "Phase 3 Location"):
        return
    prepend_child(
        loc_topic,
        "Final graph may include N/S/W/E views — those are Phase 3 Location Agent fills; Phase 1 only name+id scaffolds",
        template=template,
    )


# ---------------------------------------------------------------------------
# Schema examples top-key notes
# ---------------------------------------------------------------------------

EXAMPLE_NOTES = {
    "world_graph_example.json": (
        "Wire top keys: world, cast, locations, props, factions, assumptions "
        "(cast/locations/props/factions SIBLINGS of world — see Phase 1 output)"
    ),
    "story_graph_example.json": (
        "Wire top keys: logline, time_span, dialogue, narratives, key_events, assumptions "
        "(NO wrapping story key — see Phase 2 output)"
    ),
    "scene_graph_example.json": (
        "Wire top keys: scenes[], assumptions, has_more — each scene uses cast_age_state / prop_state pointers"
    ),
    "beat_graph_example.json": (
        "Wire top keys: parent_scene_id, beats[], assumptions, has_more — cast_age_state on dialogue and present"
    ),
    "frames_graph_example.json": (
        "Wire: visual shot fields + parent ids; dialogue/time_of_day often pipeline-mapped from beat (hybrid)"
    ),
    "cast_graph_example.json": (
        "Wire: cast owns ages[]; each age owns states[] — Phase 3 unit for one cast_id; age_id matches World ages"
    ),
    "location_graph_example.json": (
        "Wire: per sub_location or assembled main — Phase 3 views N/S/W/E; neutral base state"
    ),
    "prop_graph_example.json": (
        "Wire: prop_id + states[] — prop owns states; downstream prop_state {prop_id, state_id}"
    ),
}


def fix_examples(one: ET.Element, template: ET.Element) -> None:
    for path, topic in find_paths(one):
        name = path[-1]
        if name not in EXAMPLE_NOTES:
            continue
        note = EXAMPLE_NOTES[name]
        # skip if already has this wire top keys note
        if has_note(topic, "Wire top keys") or has_note(topic, note[:40]):
            continue
        prepend_child(topic, note, template=template)
        print("example note:", name, "at", " > ".join(path[-3:]))


# ---------------------------------------------------------------------------
# Age id wire naming under schema cast
# ---------------------------------------------------------------------------

def fix_age_id_naming(one: ET.Element, template: ET.Element) -> None:
    for path, topic in find_paths(one):
        if path[-1] != "cast":
            continue
        if "Schema Graph" not in path or "species" not in path:
            continue
        if has_note(topic, "age id wire"):
            continue
        add_child(
            topic,
            "age id wire: World ages use id; Cast enrich uses age_id — same cast_age node; states[] hang under the age",
            template=template,
        )
        print("age id note on schema cast")


def fix_phase1_cast_age_id(one: ET.Element, template: ET.Element) -> None:
    for path, topic in find_paths(one):
        if "Phase 1" not in path:
            continue
        if path[-1] not in ("cast[]", "cast"):
            continue
        if "world.json" not in path and "wire format" not in " ".join(path).lower():
            continue
        if has_note(topic, "age id wire"):
            continue
        # only wire format cast[]
        if "Coalesced" in " ".join(path):
            continue
        add_child(
            topic,
            "age id wire: Phase 1 ages[].id (or age_id); Phase 3 enrich ages[].age_id must match — cast owns ages owns states",
            template=template,
        )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def process_document(doc_path: Path) -> None:
    tree = ET.parse(doc_path)
    root = tree.getroot()
    one = root.find(f".//{AP}OneTopic/{AP}Topic")
    if one is None:
        raise RuntimeError("No root topic")
    template = leaf_template(one)

    fix_pahse3_typo(one)

    for path, topic in find_paths(one):
        if path[-1] == "Agent Pipeline":
            print("global Agent Pipeline")
            fix_agent_pipeline_global(topic, template)
        if path[-1] == "what it is?" and "Schema Graph" in path:
            print("global Schema Graph")
            fix_schema_graph_global(topic, template)

        if path[-1] == "story.json" and "Phase 2" in path:
            print("Phase 2 story.json")
            fix_story_json(topic, template)

        if path[-1] == "outputs" and ("Phase 3" in path or "Pahse 3" in path or "entity_enrichment" in path):
            # entity_enrichment outputs
            if "entity_enrichment" in path:
                print("Phase 3 outputs")
                fix_phase3_outputs(topic, template)

        if path[-1] == "scenes.json" and "Phase 4" in path:
            print("Phase 4 scenes.json")
            fix_scenes_json(topic, template)

        if path[-1] == "scene_id_beat.json" and "Phase 5" in path:
            print("Phase 5 beats wire")
            fix_beats_wire(topic, template)

        if path[-1] == "output" and "Phase 6" in path and "per event" in path:
            print("Phase 6 frame output")
            fix_frame_output(topic, template)

        if path[-1] in ("locations[]", "locations") and "Phase 1" in path and "wire format" in " ".join(path).lower():
            if "Coalesced" not in " ".join(path):
                print("Phase 1 locations scaffold")
                fix_phase1_locations(topic, template)

        if path[-1] == "locations" and "Schema Graph" in path and "world" in path and "owns" in path:
            if "edges" not in path:
                print("Schema locations views timing")
                fix_schema_locations_views(topic, template)

    fix_examples(one, template)
    fix_age_id_naming(one, template)
    fix_phase1_cast_age_id(one, template)

    tree.write(doc_path, encoding="UTF-8", xml_declaration=True)


def pack_mmap(extract_dir: Path, out_mmap: Path) -> None:
    if out_mmap.exists():
        out_mmap.unlink()
    with zipfile.ZipFile(out_mmap, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in extract_dir.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(extract_dir).as_posix())


def verify(doc_path: Path) -> None:
    tree = ET.parse(doc_path)
    one = tree.getroot().find(f".//{AP}OneTopic/{AP}Topic")
    markers = [
        "NORTHSTAR dual shape",
        "Phase 2 wire format",
        "Phase 4 wire format",
        "Phase 3 wire",
        "Phase 5 wire",
        "Phase 6 wire",
        "cast owns ages",
    ]
    blob = ""
    for _p, t in find_paths(one):
        blob += text_of(t) + "\n"
    print("\n=== marker check ===")
    for m in markers:
        print(("OK" if m.lower() in blob.lower() else "MISSING"), m)


def main() -> None:
    downloads = Path(r"C:\Users\Nikoles\Downloads\Story Atom.mmap")
    workspace = Path(
        r"C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\story atom\Story Atom.mmap"
    )
    src = downloads if downloads.is_file() else workspace
    tmp = Path(os.environ["TEMP"]) / "story_atom_mmap_northstar"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(src, "r") as zf:
        zf.extractall(tmp)

    process_document(tmp / "Document.xml")
    pack_mmap(tmp, downloads)
    pack_mmap(tmp, workspace)
    verify(tmp / "Document.xml")
    print("\nWrote:", downloads)
    print("Wrote:", workspace)


if __name__ == "__main__":
    main()
