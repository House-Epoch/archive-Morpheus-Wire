"""Prompt module loader for the render-side templates Morpheus still owns.

Story Atom authors every story prompt. Morpheus keeps only the handful of
media-edit templates under ``pipeline/prompts/R_templates`` (edit presets,
reframe, the no-spatial frame lead, the video beat prompt). The role-stack
assembler for the retired ensemble authoring engine was removed on 2026-09-03.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

PROMPT_ROOT = Path(__file__).resolve().parents[1] / "prompts"
_LEGACY_PREFIX = "shared/"


def _resolve(relative: str) -> Path:
    rel = str(relative or "").replace("\\", "/").strip("/")
    if rel.startswith(_LEGACY_PREFIX):
        rel = rel[len(_LEGACY_PREFIX):]
    path = (PROMPT_ROOT / rel).resolve()
    if PROMPT_ROOT.resolve() not in path.parents:
        raise FileNotFoundError(f"prompt module escapes the prompt root: {relative}")
    return path


@lru_cache(maxsize=256)
def read_prompt_module(relative: str) -> str:
    """Return the stripped text of one prompt module (missing files raise)."""
    return _resolve(relative).read_text(encoding="utf-8").strip()


@lru_cache(maxsize=256)
def prompt_module_hash(relative: str) -> str:
    """Stable SHA-256 of one prompt module, for spend-plan fingerprints.

    Same construction as the retired role-stack hasher (text + NUL separator)
    so fingerprints recorded before 2026-09-03 keep matching.
    """
    digest = hashlib.sha256()
    digest.update(read_prompt_module(relative).encode("utf-8"))
    digest.update(b"\0")
    return digest.hexdigest()
