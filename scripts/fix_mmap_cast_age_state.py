"""Annotate Story Atom.mmap: cast owns ages; ages own states; pointer = cast_age_state.

Does not remove existing field trees — adds ownership / phase labels in the same
mind-map topic style.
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
    return any(n in text_of(c).lower() for c in children(parent))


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


def annotate_schema_cast(cast_topic: ET.Element, template: ET.Element) -> None:
    """Schema Graph cast node: ownership chain + phase fill."""
    if not has_note(cast_topic, "cast owns ages"):
        chain = prepend_child(
            cast_topic,
            "DAG: cast owns ages (cast_age); each age owns states — pointer cast_age_state = {cast_id, age_id, state_id}",
            template=template,
        )
        add_child(chain, "cast (permanent person) — Phase 1 World: name, genotype, relations, ages[] ids/labels", template=template)
        add_child(chain, "age / cast_age (timeline anchor) — Phase 1 declares; do not invent new ages in Phase 3", template=template)
        add_child(chain, "state (wardrobe/condition at that age) — Phase 3 Cast Agent fills under each declared age", template=template)
        add_child(
            chain,
            "Downstream scenes/beats/frames edge people ONLY via cast_age_state — never bare cast alone when state matters",
            template=template,
        )

    # Rename/clarify ages: and state: if present
    for c in children(cast_topic):
        label = text_of(c)
        low = label.lower().rstrip(":")
        if low in ("ages", "ages:") or label.startswith("ages"):
            if "owns" not in label.lower():
                set_text(c, "ages[] (cast owns ages / cast_age nodes)")
            if not has_note(c, "owns states"):
                prepend_child(
                    c,
                    "each age OWNS states[] — wardrobe, physiological, voice live on the state, not on the cast root",
                    template=template,
                )
            for c2 in children(c):
                if text_of(c2).lower().startswith("state"):
                    if "owns" not in text_of(c2).lower() and "phase 3" not in text_of(c2).lower():
                        set_text(c2, "states[] (age owns states — Phase 3 fill)")
                    break


def annotate_phase1_cast(cast_topic: ET.Element, template: ET.Element) -> None:
    if has_note(cast_topic, "declare ages only"):
        return
    n = prepend_child(
        cast_topic,
        "Phase 1: declare ages only (id, label, years/approx) — permanent timeline anchors; NO wardrobe states here",
        template=template,
    )
    add_child(
        n,
        "DAG still holds: cast owns ages; states hang under ages later (Phase 3)",
        template=template,
    )
    for c in children(cast_topic):
        if text_of(c).lower().startswith("ages"):
            set_text(c, "ages[] — cast owns these cast_age nodes (Phase 1)")
            if not has_note(c, "no states"):
                add_child(c, "no states[] yet — Phase 3 expands each age_id into states", template=template)


def annotate_phase3_cast_agent(cast_agent: ET.Element, template: ET.Element) -> None:
    if has_note(cast_agent, "declared age"):
        # still ensure per age wording
        pass
    if not has_note(cast_agent, "cast owns ages"):
        n = prepend_child(
            cast_agent,
            "DAG unit: expand under each declared age — cast owns age; age owns states (do not invent new ages)",
            template=template,
        )
        add_child(n, "wire output: { cast_id, ages: [ { age_id, states: [ { id, label, wardrobe, physiological } ] } ] }", template=template)
        add_child(n, "every ages[].age_id MUST match World-declared cast ages", template=template)

    for c in children(cast_agent):
        if text_of(c).lower().startswith("per age"):
            set_text(c, "per declared age (cast_age): add states[] the age owns")
            if not has_note(c, "state is"):
                add_child(
                    c,
                    "state = wardrobe/condition change at that age (on duty, at home, formal, injured, …)",
                    template=template,
                )


def annotate_cast_graph_example(ex: ET.Element, template: ET.Element) -> None:
    if has_note(ex, "cast owns"):
        return
    prepend_child(
        ex,
        "Shape: cast owns ages[]; each age owns states[] — this example is the Phase 3 enrich unit for one cast_id",
        template=template,
    )


def annotate_pointer_mentions(root: ET.Element, template: ET.Element) -> None:
    """Where cast_age_state appears as a bare leaf, add ownership gloss once under first story dialogue assign."""
    for path, topic in find_paths(root):
        if path[-1] != "cast_age_state":
            continue
        # only annotate if no children explaining
        if children(topic) and any("cast_id" in text_of(c) for c in children(topic)):
            continue
        if has_note(topic, "cast_id"):
            continue
        # add structure under the leaf
        add_child(topic, "{ cast_id, age_id, state_id } — points into cast → age → state DAG", template=template)
        add_child(topic, "cast owns age; age owns state; edge never invents a free-floating person look", template=template)


def process(doc: Path) -> None:
    tree = ET.parse(doc)
    root = tree.getroot()
    one = root.find(f".//{AP}OneTopic/{AP}Topic")
    if one is None:
        raise RuntimeError("no root topic")
    template = leaf_template(one)

    # Schema Graph: only the entity cast node (world owns species owns cast),
    # not narrative/scene edge labels also named "cast".
    for path, topic in find_paths(one):
        if "Schema Graph" not in path or path[-1] != "cast":
            continue
        joined = " > ".join(path)
        if "species" in path and "owns" in path and "edges" not in path and "entities present" not in joined:
            print("schema cast entity:", " > ".join(path[-6:]))
            annotate_schema_cast(topic, template)

    # Phase 1 wire cast[]
    for path, topic in find_paths(one):
        if "Phase 1" in path and path[-1] in ("cast[]", "cast"):
            if "wire format" in " > ".join(path).lower() or "world.json" in path:
                print("phase1 cast:", " > ".join(path[-5:]))
                annotate_phase1_cast(topic, template)

    # Phase 3 Cast Agent
    for path, topic in find_paths(one):
        if path[-1] == "Cast Agent" and ("entity_enrich" in " ".join(path).lower() or "Pahse 3" in path or "Phase 3" in path):
            print("phase3 cast agent:", " > ".join(path[-4:]))
            annotate_phase3_cast_agent(topic, template)

    # cast_graph_example
    for path, topic in find_paths(one):
        if path[-1] == "cast_graph_example.json":
            print("example:", " > ".join(path[-3:]))
            annotate_cast_graph_example(topic, template)

    annotate_pointer_mentions(one, template)

    tree.write(doc, encoding="UTF-8", xml_declaration=True)


def main() -> None:
    import argparse
    import sys
    from pathlib import Path as _Path

    sys.path.insert(0, str(_Path(__file__).resolve().parent))
    from mmap_paths import add_mmap_path_args, pack_mmap, resolve_mmap_paths, temp_extract_dir

    parser = argparse.ArgumentParser(description="Annotate cast→age→state ownership in Story Atom.mmap")
    add_mmap_path_args(parser)
    args = parser.parse_args()
    downloads, workspace = resolve_mmap_paths(args.downloads, args.workspace)
    src = downloads if downloads.is_file() else workspace
    tmp = temp_extract_dir("story_atom_mmap_cast_age")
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
