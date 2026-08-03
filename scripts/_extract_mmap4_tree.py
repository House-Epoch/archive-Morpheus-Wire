"""Rebuild Story Atom (4).mmap hierarchy from Document.xml topics."""

from __future__ import annotations

import html
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(r"C:\Users\Nikoles\Downloads\Story Atom (4).mmap")
OUT = ROOT / "docs" / "v1.2" / "mmap-prompt-extract-v4"
NS = {
    "ap": "http://schemas.mindjet.com/MindManager/Application/2003",
    "cor": "http://schemas.mindjet.com/MindManager/Core/2003",
    "pri": "http://schemas.mindjet.com/MindManager/Primitive/2003",
}


@dataclass
class Node:
    text: str
    children: list["Node"] = field(default_factory=list)
    oid: str = ""


def topic_text(topic: ET.Element) -> str:
    text_el = topic.find("ap:Text", NS)
    if text_el is None:
        return ""
    raw = text_el.get("PlainText") or ""
    return html.unescape(raw).strip()


def walk(topic: ET.Element) -> Node:
    node = Node(text=topic_text(topic), oid=topic.get("OId") or "")
    sub = topic.find("ap:SubTopics", NS)
    if sub is not None:
        for child in sub.findall("ap:Topic", NS):
            node.children.append(walk(child))
    return node


def flatten_lines(node: Node, depth: int = 0) -> list[str]:
    lines: list[str] = []
    if node.text:
        lines.append(("  " * depth) + node.text)
    for child in node.children:
        lines.extend(flatten_lines(child, depth + 1))
    return lines


def find_nodes(node: Node, predicate) -> list[Node]:
    hits: list[Node] = []
    if predicate(node):
        hits.append(node)
    for child in node.children:
        hits.extend(find_nodes(child, predicate))
    return hits


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(SRC) as zf:
        xml = zf.read("Document.xml")
    root = ET.fromstring(xml)
    # Document root may wrap OneTopic / Map
    topics = root.findall(".//ap:OneTopic/ap:Topic", NS)
    if not topics:
        topics = root.findall("./ap:OneTopic/ap:Topic", NS)
    if not topics:
        # fallback: first top-level topic with many children
        topics = root.findall(".//ap:Topic", NS)[:1]
    tree = walk(topics[0]) if topics else Node(text="(empty)")

    # Full outline
    outline = flatten_lines(tree)
    (OUT / "full_outline.txt").write_text("\n".join(outline), encoding="utf-8")
    print(f"outline_lines={len(outline)}")
    print("ROOT:", tree.text)
    print("ROOT children:", len(tree.children), [c.text[:60] for c in tree.children[:20]])

    # Find SYSTEM PROMPT nodes and dump their subtrees
    sys_nodes = find_nodes(
        tree,
        lambda n: n.text.upper().startswith("SYSTEM PROMPT")
        or "AUTHORITY" in n.text.upper()
        or n.text.upper().startswith("CREATIVE FREEDOM"),
    )
    print(f"system_like_nodes={len(sys_nodes)}")
    for i, n in enumerate(sys_nodes):
        body = "\n".join(flatten_lines(n))
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", n.text)[:80]
        path = OUT / f"tree_role_{i:02d}_{safe}.md"
        path.write_text(body + "\n", encoding="utf-8")
        print(f"  {i:02d} children={len(n.children)} lines={len(body.splitlines())} | {n.text[:100]}")

    # Top-level branches summary
    summary = ["# Story Atom (4).mmap structure", "", f"Root: {tree.text}", ""]
    for child in tree.children:
        summary.append(f"## {child.text}")
        for gc in child.children[:40]:
            summary.append(f"- {gc.text} ({len(gc.children)} children)")
        if len(child.children) > 40:
            summary.append(f"- ... +{len(child.children) - 40} more")
        summary.append("")
    (OUT / "structure.md").write_text("\n".join(summary), encoding="utf-8")

    # Print first 80 outline lines with interesting keywords
    for line in outline:
        if any(
            k in line.lower()
            for k in (
                "authority",
                "deterministic",
                "ai owns",
                "runtime",
                "technical",
                "semantic",
                "fail",
                "schema",
                "agent",
                "system prompt",
            )
        ):
            print("HIT:", line[:160])


if __name__ == "__main__":
    main()
