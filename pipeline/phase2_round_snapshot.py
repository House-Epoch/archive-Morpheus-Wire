"""Phase 2 round graph snapshot helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def build_round_graph_snapshot(project_dir: Path) -> dict[str, Any]:
    """Return a lightweight graph-shaped dict for Phase 2 guiding agents."""
    snapshot: dict[str, Any] = {
        "cast": {},
        "locations": {},
        "props": {},
        "frames": {},
        "frame_order": [],
    }

    bible_dir = project_dir / "bible"
    for kind, key in [("cast", "cast"), ("locations", "locations"), ("props", "props")]:
        bible_path = bible_dir / f"bible_{kind}.json"
        if not bible_path.exists():
            continue
        try:
            data = json.loads(bible_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get(key) or list(data.values())
        else:
            items = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            ident = (
                item.get(f"{key.rstrip('s')}_id")
                or item.get(f"{kind.rstrip('s')}_id")
                or item.get("id")
            )
            if ident:
                snapshot[key][ident] = item

    creative_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_path.exists():
        return snapshot
    text = creative_path.read_text(encoding="utf-8", errors="replace")

    contract_re = re.compile(
        r"///FRAME_CONTRACT:\s*(?:beat_id|scene_id)=((?:scene|beat)_\w+) "
        r"\| local_frame=(\d+)\n(.*?)(?=^///|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    cast_field_re = re.compile(r"\|\s*cast\.([^.]+)\.([^:]+):\s*(.*)")
    prop_field_re = re.compile(r"\|\s*prop\.([^.]+)\.([^:]+):\s*(.*)")
    frame_seq = 0
    for match in contract_re.finditer(text):
        frame_seq += 1
        frame_id = f"f_{frame_seq:03d}"
        scene_id = match.group(1)
        block = match.group(3)
        snapshot["frames"][frame_id] = {
            "frame_id": frame_id,
            "scene_id": scene_id,
            "directing": {},
            "cast_visible": [],
            "cast_ids": [],
            "prop_visible": [],
            "prop_ids": [],
        }
        snapshot["frame_order"].append(frame_id)

        movement_path_match = re.search(r"\|\s*directing\.movement_path:\s*(.+)", block)
        if movement_path_match:
            snapshot["frames"][frame_id]["directing"]["movement_path"] = (
                movement_path_match.group(1).strip()
            )
        for cast_match in cast_field_re.finditer(block):
            cast_id = cast_match.group(1).strip()
            field = cast_match.group(2).strip()
            value = cast_match.group(3).strip()
            frame = snapshot["frames"][frame_id]
            records = frame.setdefault("cast_visible", [])
            record = next((item for item in records if item.get("cast_id") == cast_id), None)
            if record is None:
                record = {"cast_id": cast_id, "frame_id": frame_id}
                records.append(record)
            record[field] = value
            if cast_id not in frame["cast_ids"]:
                frame["cast_ids"].append(cast_id)
        for prop_match in prop_field_re.finditer(block):
            prop_id = prop_match.group(1).strip()
            field = prop_match.group(2).strip()
            value = prop_match.group(3).strip()
            frame = snapshot["frames"][frame_id]
            records = frame.setdefault("prop_visible", [])
            record = next((item for item in records if item.get("prop_id") == prop_id), None)
            if record is None:
                record = {"prop_id": prop_id, "frame_id": frame_id}
                records.append(record)
            record[field] = value
            if prop_id not in frame["prop_ids"]:
                frame["prop_ids"].append(prop_id)
    return snapshot


__all__ = ["build_round_graph_snapshot"]
