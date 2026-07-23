"""Add northstar ID contract notes to Story Atom.mmap (node id vs pointer *_id)."""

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
    return (t.get("PlainText") or "").strip() if t is not None else ""


def set_text(topic: ET.Element, plain: str) -> None:
    t = topic.find(f"{AP}Text")
    if t is None:
        t = ET.SubElement(topic, f"{AP}Text")
    t.set("PlainText", plain)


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
        return topic
    topic = ET.Element(f"{AP}Topic")
    topic.set("OId", base64.b64encode(os.urandom(12)).decode("ascii"))
    ET.SubElement(topic, f"{AP}Text").set("PlainText", plain)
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


def process(doc: Path) -> None:
    tree = ET.parse(doc)
    one = tree.getroot().find(f".//{AP}OneTopic/{AP}Topic")
    template = leaf_template(one)

    for path, topic in find_paths(one):
        if path[-1] == "Agent Pipeline" and not has_note(topic, "ID contract"):
            n = prepend_child(
                topic,
                "ID contract: graph NODES use field id; POINTERS / enrich FKs use *_id (cast_id, age_id, state_id, prop_id)",
                template=template,
            )
            add_child(
                n,
                "Age special case: World cast.ages[].id (node); Phase 3 enrich ages[].age_id (FK, same string); states[].id → pointer state_id",
                template=template,
            )
            add_child(
                n,
                "DAG: cast owns ages (cast_age); age owns states; edges = cast_age_state {cast_id, age_id, state_id}",
                template=template,
            )
            print("Agent Pipeline ID contract")

        if path[-1] == "cast_graph_example.json" and not has_note(topic, "age_id is FK"):
            prepend_child(
                topic,
                "age_id is FK to world cast.ages[].id (same value); each age owns states[] with state id; pointer uses state_id",
                template=template,
            )
            print("cast_graph_example note")

        if path[-1] in ("cast[]",) and "Phase 1" in path and "wire format" in " ".join(path).lower():
            if "Coalesced" in " ".join(path):
                continue
            if not has_note(topic, "ages[].id"):
                add_child(
                    topic,
                    "ages[].id = cast_age node id (canonical on world); enrich will echo as age_id",
                    template=template,
                )
                print("phase1 cast ages[].id")

        if path[-1] == "Cast Agent" and "entity_enrich" in " ".join(path).lower():
            if not has_note(topic, "age_id is FK"):
                prepend_child(
                    topic,
                    "age_id is FK to world ages[].id — match values exactly; do not invent ages; states hang under each age_id",
                    template=template,
                )
                print("Cast Agent age_id FK")

        if path[-1] == "story.json" and "Phase 2" in path:
            if not has_note(topic, "hoist"):
                # under wire branch if present
                for c in children(topic):
                    if "wire format" in text_of(c).lower() and not has_note(c, "hoist"):
                        add_child(
                            c,
                            "Runtime also hoists if model wraps {story:{…}} — prefer flat root",
                            template=template,
                        )
                        print("story hoist note")
                        break

    tree.write(doc, encoding="UTF-8", xml_declaration=True)


def main() -> None:
    import argparse
    import sys
    from pathlib import Path as _Path

    sys.path.insert(0, str(_Path(__file__).resolve().parent))
    from mmap_paths import add_mmap_path_args, pack_mmap, resolve_mmap_paths, temp_extract_dir

    parser = argparse.ArgumentParser(description="Annotate ID contract notes in Story Atom.mmap")
    add_mmap_path_args(parser)
    args = parser.parse_args()
    downloads, workspace = resolve_mmap_paths(args.downloads, args.workspace)
    src = downloads if downloads.is_file() else workspace
    tmp = temp_extract_dir("story_atom_mmap_id_contract")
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
