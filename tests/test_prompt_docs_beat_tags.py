from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SCAN_ROOTS = (
    Path("agent_prompts"),
    Path("docs"),
)

SCAN_FILES = (
    Path("README.md"),
    Path("MORPHEUS_REDESIGN_CHECKLIST.md"),
)

SKIP_DIRS = {
    Path("docs/Architecture"),
}

OBSOLETE_TAGS = ("///SCENE", "///SCENE_STAGING")


def _is_skipped(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    return any(rel == skip or skip in rel.parents for skip in SKIP_DIRS)


def _iter_text_files() -> list[Path]:
    files: list[Path] = []
    for rel_root in SCAN_ROOTS:
        root = ROOT / rel_root
        for path in root.rglob("*"):
            if not path.is_file() or _is_skipped(path):
                continue
            if path.suffix.lower() in {".md", ".txt"}:
                files.append(path)
    for rel_file in SCAN_FILES:
        path = ROOT / rel_file
        if path.exists():
            files.append(path)
    return sorted(set(files))


def test_prompt_and_live_docs_use_beat_tags() -> None:
    violations: list[str] = []
    for path in _iter_text_files():
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if any(tag in line for tag in OBSOLETE_TAGS):
                violations.append(f"{rel}:{line_number}: {line.strip()}")

    assert not violations, (
        "Prompt and live documentation surfaces must use ///BEAT tags; "
        "do not reintroduce obsolete ///SCENE tags.\n"
        + "\n".join(violations)
    )
