"""Extract agent-prompt-like topics from Story Atom mmap for reconciliation."""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MMAP = ROOT / "Story Atom (3).mmap"
OUT = ROOT / "docs" / "v1.2" / "mmap-prompt-extract"


def main() -> None:
    with zipfile.ZipFile(MMAP) as zf:
        xml = zf.read("Document.xml").decode("utf-8")
    texts = [html.unescape(m.group(1)) for m in re.finditer(r'PlainText="([^"]*)"', xml)]
    OUT.mkdir(parents=True, exist_ok=True)

    # Named prompt files referenced by the map
    names = [
        "output_mandate.md",
        "world_prompt.md",
        "story_agent.md",
        "cast_agent.md",
        "location_agent.md",
        "location_prompt.md",
        "prop_agent.md",
        "scene_agent.md",
        "Scene_Agent.md",
        "beat_agent.md",
        "Beat_Agent.md",
        "frame_agent.md",
        "Frame_Agent.md",
        "context_contract.md",
        "species_enum.md",
        "world_schema_directive.md",
        "strict.md",
        "balanced.md",
        "creative.md",
        "trailer.md",
        "comic.md",
        "short-film.md",
        "full-feature.md",
        "feature-length.md",
    ]

    # Index by exact topic text that looks like a filename or SYSTEM PROMPT
    by_key: dict[str, list[str]] = {}
    system_prompts: list[str] = []
    for t in texts:
        low = t.strip()
        if not low:
            continue
        if low in names or low.lower() in {n.lower() for n in names}:
            by_key.setdefault(low, []).append(t)
        if low.startswith("SYSTEM PROMPT") or "GLOBAL OUTPUT AND AUTHORITY MANDATE" in low:
            system_prompts.append(t)
        if low.endswith(".md") and len(low) < 80:
            by_key.setdefault(low, []).append(t)

    (OUT / "index.txt").write_text(
        "\n".join(
            [
                f"topics={len(texts)}",
                f"system_prompt_blocks={len(system_prompts)}",
                f"named_keys={sorted(by_key)}",
                "",
                "LONG TOPICS (>500 chars) heads:",
            ]
            + [f"{len(t):5d} | {t[:120].replace(chr(10), ' ')}" for t in texts if len(t) > 500]
        ),
        encoding="utf-8",
    )

    for i, block in enumerate(system_prompts):
        (OUT / f"system_prompt_{i:02d}.md").write_text(block.strip() + "\n", encoding="utf-8")

    # Also dump any topic that contains 'You are the Story Atom' or 'SYSTEM PROMPT —'
    role_blocks = [
        t
        for t in texts
        if (
            t.startswith("SYSTEM PROMPT")
            or t.startswith("You are the Story Atom")
            or t.startswith("You are World Agent")
            or t.startswith("You are Prop Agent")
            or t.startswith("You are the cast agent")
            or "GLOBAL OUTPUT AND AUTHORITY MANDATE" in t
            or (t.startswith("CREATIVE FREEDOM") and len(t) > 200)
            or (t.startswith("SCOPE =") and len(t) > 200)
        )
    ]
    for i, block in enumerate(role_blocks):
        # derive slug
        first = block.splitlines()[0][:60]
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", first).strip("_")[:50]
        (OUT / f"role_{i:02d}_{slug}.md").write_text(block.strip() + "\n", encoding="utf-8")

    print(f"wrote {OUT}")
    print(f"system_prompts={len(system_prompts)} role_blocks={len(role_blocks)}")
    for p in sorted(OUT.glob("*.md")):
        print(p.name, p.stat().st_size)


if __name__ == "__main__":
    main()
