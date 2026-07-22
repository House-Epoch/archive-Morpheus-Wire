"""Restructure Story Atom.mmap Phase 1 world.json + Schema Graph notes.

Distinguishes:
  - Phase 1 wire format (root siblings: world + cast/locations/props/factions)
  - Coalesced DAG (world owns cast/locations/props/factions)

Preserves MindManager topic pattern (tree under output/schema).
"""

from __future__ import annotations

import base64
import os
import shutil
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

AP = "{http://schemas.mindjet.com/MindManager/Application/2003}"
NSMAP = {
    "ap": "http://schemas.mindjet.com/MindManager/Application/2003",
    "cor": "http://schemas.mindjet.com/MindManager/Core/2003",
    "pri": "http://schemas.mindjet.com/MindManager/Primitive/2003",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
}

# Register so write keeps prefixes reasonably
for prefix, uri in NSMAP.items():
    if prefix != "ap":
        ET.register_namespace(prefix, uri)
ET.register_namespace("ap", NSMAP["ap"])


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


def subtopics_el(topic: ET.Element) -> ET.Element:
    st = topic.find(f"{AP}SubTopics")
    if st is None:
        st = ET.SubElement(topic, f"{AP}SubTopics")
    return st


def children(topic: ET.Element) -> list[ET.Element]:
    st = topic.find(f"{AP}SubTopics")
    if st is None:
        return []
    return list(st.findall(f"{AP}Topic"))


def clear_children(topic: ET.Element) -> None:
    st = topic.find(f"{AP}SubTopics")
    if st is not None:
        for c in list(st):
            st.remove(c)


def make_topic(plain: str, template: ET.Element | None = None) -> ET.Element:
    """Create a Topic; clone structural bits from template when available."""
    if template is not None:
        topic = ET.fromstring(ET.tostring(template, encoding="utf-8"))
        # strip subtopics from clone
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


def find_paths(topic: ET.Element, path: list[str] | None = None):
    path = path or []
    t = text_of(topic)
    cur = path + [t]
    yield cur, topic
    for c in children(topic):
        yield from find_paths(c, cur)


def find_first(root_topic: ET.Element, predicate) -> tuple[list[str], ET.Element] | None:
    for path, topic in find_paths(root_topic):
        if predicate(path, topic):
            return path, topic
    return None


def clone_branch(src: ET.Element) -> ET.Element:
    return ET.fromstring(ET.tostring(src, encoding="utf-8"))


def reparent_children(src_parent: ET.Element, dest_parent: ET.Element) -> None:
    """Move all child topics from src to dest."""
    src_st = src_parent.find(f"{AP}SubTopics")
    if src_st is None:
        return
    dest_st = subtopics_el(dest_parent)
    for c in list(src_st.findall(f"{AP}Topic")):
        src_st.remove(c)
        dest_st.append(c)


def fix_phase1_world_json(world_json_topic: ET.Element) -> None:
    """
    Restructure:

    world.json
      - Phase 1 wire format (agent emits this JSON root)
          - world  (bible fields ONLY: era, advancements, principles, species)
          - cast[]
          - locations[]
          - props[]
          - factions[]
          - assumptions[] optional
          - BINDING: cast/locations/props/factions are SIBLINGS of world — not children
      - Coalesced DAG after package (same pattern as Schema Graph owns)
          - world owns cast, locations, props, factions (trickle / ancestors)
          - package attaches Phase 1 sibling arrays under world for final graph
    """
    # Find existing "world" child that currently holds everything
    old_world = None
    for c in children(world_json_topic):
        if text_of(c) == "world":
            old_world = c
            break
    if old_world is None:
        raise RuntimeError("world.json has no child 'world' to restructure")

    # Template leaf for new topics
    template = None
    for c in children(old_world):
        template = c
        break
    if template is None:
        template = old_world

    # Classify children of old world into bible vs entity lists
    bible_names = {"era", "advancements", "species", "principles"}
    entity_names = {"cast", "locations", "props", "factions", "assumptions"}
    # also match prefixes like era: "..."
    def kind(name: str) -> str:
        n = name.lower().strip()
        base = n.split(":")[0].strip()
        if base in bible_names or any(n.startswith(b) for b in bible_names):
            return "bible"
        if base in entity_names or any(n.startswith(e) for e in entity_names):
            return "entity"
        # default: keep under bible if unknown field-ish
        return "bible"

    bible_children = []
    entity_children = []
    for c in list(children(old_world)):
        k = kind(text_of(c))
        if k == "entity":
            entity_children.append(c)
        else:
            bible_children.append(c)

    # Detach all from old world
    old_st = old_world.find(f"{AP}SubTopics")
    if old_st is not None:
        for c in list(old_st.findall(f"{AP}Topic")):
            old_st.remove(c)

    # Clear world.json children (will rebuild)
    # Keep nothing under world.json initially
    clear_children(world_json_topic)

    # --- Branch A: Phase 1 wire format ---
    wire = add_child(
        world_json_topic,
        'Phase 1 wire format (agent emits this JSON root)',
        template=template,
    )
    binding = add_child(
        wire,
        'BINDING: cast, locations, props, factions are top-level SIBLINGS of "world" — never nested inside "world"',
        template=template,
    )
    add_child(
        binding,
        'Wrong: { "world": { "cast": [], "locations": [] } }  → enrich/wiki see empty lists',
        template=template,
    )
    add_child(
        binding,
        'Correct: { "world": { era, advancements, principles, species }, "cast": [], "locations": [], "props": [], "factions": [] }',
        template=template,
    )
    add_child(
        wire,
        'Owns/DAG language is for package graph — wire format uses sibling arrays so Phase 3 can fan out',
        template=template,
    )

    # world (bible only)
    wire_world = add_child(wire, "world", template=template)
    add_child(
        wire_world,
        "bible fields ONLY — no cast / locations / props / factions here",
        template=template,
    )
    # restore bible field subtrees under wire_world
    st_ww = subtopics_el(wire_world)
    for c in bible_children:
        st_ww.append(c)

    # Map entity topics to sibling array labels
    # Prefer renaming roots to cast[], locations[], etc.
    entity_map = {
        "cast": "cast[]",
        "locations": "locations[]",
        "props": "props[]",
        "factions": "factions[]",
        "assumptions": "assumptions[] (optional)",
    }
    placed = set()
    for c in entity_children:
        name = text_of(c)
        base = name.lower().split(":")[0].strip()
        label = entity_map.get(base, name)
        set_text(c, label)
        # note sibling
        if base in entity_map and base != "assumptions":
            # prepend a note as first child if not present
            pass
        subtopics_el(wire).append(c)
        placed.add(base)

    for key, label in entity_map.items():
        if key not in placed and key != "assumptions":
            # create empty scaffold if missing
            node = add_child(wire, label, template=template)
            add_child(node, "array of entity nodes (Phase 1 permanent / scaffold fields)", template=template)

    # --- Branch B: Coalesced DAG ---
    dag = add_child(
        world_json_topic,
        "Coalesced DAG after package (Schema Graph pattern — world trickles down)",
        template=template,
    )
    add_child(
        dag,
        "package/coalesce ATTACHES Phase 1 sibling arrays under world for the final graph",
        template=template,
    )
    owns = add_child(dag, "world owns (DAG edges / ancestors for slices)", template=template)
    for label in ("cast", "locations", "props", "factions"):
        ch = add_child(owns, label, template=template)
        add_child(
            ch,
            "owned node — receives world bible as ancestor context (era, advancements, species, principles)",
            template=template,
        )
    add_child(
        dag,
        "fields on world: era, advancements, principles, species (same bible as wire world object)",
        template=template,
    )
    add_child(
        dag,
        'Final project_graph shape: world: { era, …, cast:[], locations:[], props:[], factions:[] }',
        template=template,
    )


def fix_schema_graph_note(what_it_is: ET.Element, template: ET.Element | None) -> None:
    """Add clarification under Schema Graph > what it is? without removing owns tree."""
    # Avoid duplicate if re-run
    for c in children(what_it_is):
        if "wire format" in text_of(c).lower() or "owns ≠" in text_of(c).lower():
            return
    note = add_child(
        what_it_is,
        "Owns = DAG ownership after package / context slices — NOT Phase 1 JSON nesting",
        template=template,
    )
    add_child(
        note,
        "Phase 1 world.json emits cast/locations/props/factions as root SIBLINGS of world (see World Agent output)",
        template=template,
    )
    add_child(
        note,
        "Coalesce attaches those arrays under world so world owns/trickles to cast, locations, props, factions",
        template=template,
    )


def fix_world_graph_example_note(example_topic: ET.Element, template: ET.Element | None) -> None:
    """Under schema example world_graph_example, note dual shape."""
    for c in children(example_topic):
        if "phase 1 wire" in text_of(c).lower():
            return
    # Insert note as first child
    st = subtopics_el(example_topic)
    note = make_topic(
        "Phase 1 wire vs final: example 'world owns X' is coalesced DAG; agent file still uses root sibling arrays",
        template=template,
    )
    # put first
    existing = list(st.findall(f"{AP}Topic"))
    for e in existing:
        st.remove(e)
    st.append(note)
    for e in existing:
        st.append(e)


def fix_world_prompt_topic(prompt_parent: ET.Element, template: ET.Element | None) -> None:
    """If world_prompt.md has nested prompt text, leave it; add sibling placement bullet under world_prompt.md."""
    # Find world_prompt.md topic
    target = None
    for path, topic in find_paths(prompt_parent):
        if path[-1] == "world_prompt.md":
            target = topic
            break
    if target is None:
        return
    for c in children(target):
        if "sibling" in text_of(c).lower() or "wire format" in text_of(c).lower():
            return
    n = add_child(
        target,
        "Wire format: emit cast/locations/props/factions as root siblings of world (DAG attach happens at package)",
        template=template,
    )
    add_child(
        n,
        "Do not nest entity arrays inside the world object in Phase 1 output",
        template=template,
    )


def process_document(doc_path: Path) -> None:
    # ElementTree needs default ns handling — parse with all namespaces intact
    tree = ET.parse(doc_path)
    root = tree.getroot()
    one = root.find(f".//{AP}OneTopic/{AP}Topic")
    if one is None:
        raise RuntimeError("No root OneTopic/Topic")

    hit = find_first(
        one,
        lambda path, _t: path[-1] == "world.json"
        and "Phase 1" in path
        and "World Agent" in path,
    )
    if not hit:
        raise RuntimeError("Phase 1 World Agent world.json not found")
    path, wj = hit
    print("Restructuring:", " > ".join(path))

    # template from a small leaf under world
    template = None
    for _p, t in find_paths(wj):
        if not children(t):
            template = t
            break
    if template is None:
        template = wj

    fix_phase1_world_json(wj)

    # Schema Graph notes
    schema = find_first(one, lambda path, _t: path[-1] == "what it is?" and "Schema Graph" in path)
    if schema:
        print("Annotating:", " > ".join(schema[0]))
        fix_schema_graph_note(schema[1], template)

    # world_graph_example under prompts (may appear twice)
    for path, topic in find_paths(one):
        if path[-1] == "world_graph_example.json":
            print("Annotating example:", " > ".join(path[-4:]))
            fix_world_graph_example_note(topic, template)

    # world_prompt under agent_prompts
    prompts = find_first(one, lambda path, _t: path[-1] in ("/agent_prompts", "agent_prompts", "prompts") or path[-1] == "prompts")
    # broader search
    for path, topic in find_paths(one):
        if path[-1] == "world_prompt.md":
            print("Annotating prompt:", " > ".join(path[-3:]))
            fix_world_prompt_topic(topic if False else one, template)
            # fix on the topic itself
            for c in children(topic):
                if "sibling" in text_of(c).lower():
                    break
            else:
                n = add_child(
                    topic,
                    "Wire format: emit cast/locations/props/factions as root siblings of world (DAG attach at package)",
                    template=template,
                )
                add_child(
                    n,
                    "Do not nest entity arrays inside the world object in Phase 1 output",
                    template=template,
                )
            break

    # Write with original encoding declaration preserved
    tree.write(doc_path, encoding="UTF-8", xml_declaration=True)
    # MindManager often wants UTF-8 without breaking standalone
    raw = doc_path.read_bytes()
    # Fix declaration if needed
    if not raw.startswith(b"<?xml"):
        doc_path.write_bytes(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + raw)


def pack_mmap(extract_dir: Path, out_mmap: Path) -> None:
    if out_mmap.exists():
        out_mmap.unlink()
    with zipfile.ZipFile(out_mmap, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in extract_dir.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(extract_dir).as_posix())


def main() -> None:
    downloads = Path(r"C:\Users\Nikoles\Downloads\Story Atom.mmap")
    workspace = Path(r"C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\story atom\Story Atom.mmap")
    src = downloads if downloads.is_file() else workspace
    tmp = Path(os.environ.get("TEMP", ".")) / "story_atom_mmap_edit"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(src, "r") as zf:
        zf.extractall(tmp)

    process_document(tmp / "Document.xml")

    # Write to Downloads + workspace
    pack_mmap(tmp, downloads)
    pack_mmap(tmp, workspace)
    print("Wrote:", downloads)
    print("Wrote:", workspace)

    # Verify tree dump
    tree = ET.parse(tmp / "Document.xml")
    root = tree.getroot()
    one = root.find(f".//{AP}OneTopic/{AP}Topic")

    def dump(topic, depth=0, max_depth=8):
        if depth > max_depth:
            return
        print("  " * depth + "- " + text_of(topic)[:140])
        for c in children(topic):
            dump(c, depth + 1, max_depth)

    hit = find_first(
        one,
        lambda path, _t: path[-1] == "world.json" and "Phase 1" in path,
    )
    print("\n=== world.json after ===")
    if hit:
        dump(hit[1], 0, 6)


if __name__ == "__main__":
    main()
