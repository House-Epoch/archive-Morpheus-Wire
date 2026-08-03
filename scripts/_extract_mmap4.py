"""Extract SYSTEM PROMPTs and long topics from Story Atom (4).mmap."""

from __future__ import annotations

import html
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_CANDIDATES = [
    Path(r"C:\Users\Nikoles\Downloads\Story Atom (4).mmap"),
    ROOT / "Story Atom (4).mmap",
]
OUT = ROOT / "docs" / "v1.2" / "mmap-prompt-extract-v4"


def main() -> None:
    src = next(p for p in SRC_CANDIDATES if p.is_file())
    shutil.copy2(src, ROOT / "Story Atom (4).mmap")
    OUT.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(src) as zf:
        xml = zf.read("Document.xml").decode("utf-8")
    texts = [html.unescape(m.group(1)) for m in re.finditer(r'PlainText="([^"]*)"', xml)]

    system_prompts = [
        t
        for t in texts
        if t.strip().startswith("SYSTEM PROMPT")
        or "GLOBAL OUTPUT AND AUTHORITY" in t
        or t.strip().startswith("CREATIVE FREEDOM PRESET")
    ]
    longs = sorted([t for t in texts if len(t) > 400], key=len, reverse=True)

    index: list[str] = [
        f"source={src}",
        f"topics={len(texts)}",
        f"system_prompt_blocks={len(system_prompts)}",
        f"long_topics={len(longs)}",
        "",
        "SYSTEM PROMPT / PRESET HEADS:",
    ]
    for i, t in enumerate(system_prompts):
        head = t.strip().splitlines()[0][:180] if t.strip() else ""
        index.append(f"{i:02d} len={len(t)} | {head}")
        (OUT / f"system_prompt_{i:02d}.md").write_text(t.strip() + "\n", encoding="utf-8")
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", head)[:100]
        (OUT / f"role_{i:02d}_{safe}.md").write_text(t.strip() + "\n", encoding="utf-8")

    index.append("")
    index.append("LONG TOPIC HEADS (>400):")
    for t in longs[:100]:
        index.append(f"{len(t):5d} | {t[:140].replace(chr(10), ' ')}")

    # Authority-related snippets
    index.append("")
    index.append("AUTHORITY / DETERMINISTIC HITS (first 40 unique snippets):")
    seen: set[str] = set()
    for t in texts:
        low = t.lower()
        if any(
            k in low
            for k in (
                "deterministic",
                "ai owns",
                "runtime owns",
                "fail-closed",
                "acceptance authority",
                "hard gate",
                "technical integrity",
                "semantic",
            )
        ):
            head = t.strip()[:200].replace("\n", " ")
            if head not in seen:
                seen.add(head)
                index.append(f"- {head}")
            if len(seen) >= 40:
                break

    (OUT / "index.txt").write_text("\n".join(index), encoding="utf-8")
    print(f"source={src}")
    print(f"topics={len(texts)} system_prompts={len(system_prompts)} longs={len(longs)}")
    print(f"wrote={OUT}")
    for i, t in enumerate(system_prompts[:30]):
        head = t.strip().splitlines()[0][:120] if t.strip() else ""
        print(f"  {i:02d} {len(t):5d} {head}")


if __name__ == "__main__":
    main()
