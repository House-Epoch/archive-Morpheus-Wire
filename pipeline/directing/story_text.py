"""Story Atom prose with its graph ids turned back into words.

Story Atom writes "cast_mara lifts prop_lantern in mode_lantern_held at
subloc_harbour_pier" because ids are what the next agent needs. A person, or an
image model, needs "Mara lifts the lantern, held, at the harbour pier". Known
ids become the entity's name; unknown ones lose their prefix. Mirrors the
studio's lib/humanizeStoryText.ts.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

_ENTITY = re.compile(r"\b(?:cast|xtr|crd|loc|subloc|prop|spc|cul)_[a-z0-9]+(?:_[a-z0-9]+)*\b", re.IGNORECASE)
_STATE = re.compile(r"\b(?:state|age|mode)_[a-z0-9]+(?:_[a-z0-9]+)*\b", re.IGNORECASE)
_MOMENT_RANGE = re.compile(r"\bchr_(\d+)\s*(?:→|->|to)\s*chr_(\d+)\b", re.IGNORECASE)
_MOMENT = re.compile(r"\bchr_(\d+)\b", re.IGNORECASE)


def entity_names(context: Any) -> dict[str, str]:
    """id -> name for every cast member, location and prop in a story context."""
    names: dict[str, str] = {}
    for key in ("cast", "locations", "props"):
        items = context.get(key) if isinstance(context, Mapping) else getattr(context, key, None)
        for cid, item in (items.items() if isinstance(items, Mapping) else []):
            if isinstance(item, Mapping) and item.get("name"):
                names[str(cid)] = str(item["name"])
    return names


def _words(token: str) -> str:
    return token.split("_", 1)[1].replace("_", " ")


def _named(match: re.Match[str], names: Mapping[str, str]) -> str:
    """The id's name, minus any of its leading words the sentence already says ("the glowing prop_bottle")."""
    name = names.get(match.group(0)) or _words(match.group(0))
    before = match.string[:match.start()].lower()
    words = name.split(" ")
    for k in range(len(words) - 1, 0, -1):
        if before.endswith(" ".join(words[:k]).lower() + " "):
            return " ".join(words[k:])
    return name


def humanize(text: str, names: Mapping[str, str] | None = None) -> str:
    names = names or {}
    text = _MOMENT_RANGE.sub(lambda m: f"moments {int(m.group(1))}–{int(m.group(2))}", text or "")
    text = _MOMENT.sub(lambda m: f"moment {int(m.group(1))}", text)
    text = _ENTITY.sub(lambda m: _named(m, names), text)
    return _STATE.sub(lambda m: _named(m, names), text)


def project_look(project_dir: Any) -> str:
    """The look the creator agreed in conversation: mood, palette, weather, camera."""
    try:
        manifest = json.loads((Path(project_dir) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    context = (manifest.get("meta") or {}).get("conversation_context") or {}
    return str(context.get("look") or "").strip() if isinstance(context, dict) else ""
