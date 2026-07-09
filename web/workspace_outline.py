"""Workspace outline and skeleton plan helpers."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from web.workspace_graph_data import load_workspace_graph_data as _graph_data
from web.workspace_state import load_json, read_text
from web.workspace_dialogue import _frame_dialogue_records_from_graph
from web.workspace_utils import _graph_registry, _safe_int


def _parse_scene_drafts(project_dir: Path) -> list[dict[str, Any]]:
    """Fallback: parse ///BEAT/SCENE tags from creative_output/scenes/ when graph is empty."""
    import re
    scenes_dir = project_dir / "creative_output" / "scenes"
    if not scenes_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for scene_file in sorted(scenes_dir.glob("scene_*_draft.md")):
        text = scene_file.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"///(?:BEAT|SCENE):\s*(.*)", text)
        if not m:
            continue
        tags: dict[str, str] = {}
        for pair in m.group(1).split("|"):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                tags[k.strip()] = v.strip()
        scene_id = tags.get("id", scene_file.stem)
        cast_list = [c.strip() for c in tags.get("cast", "").split(",") if c.strip()]
        items.append(
            {
                "id": scene_id,
                "number": len(items) + 1,
                "heading": tags.get("title", scene_id),
                "description": f"{tags.get('mood', '')} — {tags.get('int_ext', '')}. {tags.get('time_of_day', '')}".strip(" —."),
                "location": tags.get("location", ""),
                "characters": cast_list,
                "estimatedFrames": 0,
            }
        )
    return items


def _unique_warnings(*payloads: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        for item in payload.get("warnings") or []:
            text = str(item).strip()
            if text and text not in seen:
                out.append(text)
                seen.add(text)
    return out


def _camel_summary(summary: dict[str, Any]) -> dict[str, Any]:
    entity_counts = summary.get("entity_counts") if isinstance(summary.get("entity_counts"), dict) else {}
    return {
        "foundationExcerpt": str(summary.get("foundation_excerpt") or "").strip(),
        "storyPremise": str(summary.get("story_premise") or "").strip(),
        "arcSummary": str(summary.get("arc_summary") or "").strip(),
        "thematicThroughLines": [
            str(item).strip()
            for item in (summary.get("thematic_through_lines") or [])
            if str(item).strip()
        ],
        "sceneCount": _safe_int(summary.get("scene_count"), 0),
        "sceneTitles": [
            str(item).strip()
            for item in (summary.get("scene_titles") or [])
            if str(item).strip()
        ],
        "entityCounts": {
            "cast": _safe_int(entity_counts.get("cast"), 0),
            "locations": _safe_int(entity_counts.get("locations"), 0),
            "props": _safe_int(entity_counts.get("props"), 0),
        },
    }


def _build_outline_bible(project_dir: Path) -> dict[str, Any]:
    cast_payload = load_json(project_dir / "bible" / "bible_cast.json", {})
    locations_payload = load_json(project_dir / "bible" / "bible_locations.json", {})
    props_payload = load_json(project_dir / "bible" / "bible_props.json", {})
    summary_payload = load_json(project_dir / "bible" / "bible_summary.json", {})

    cast = cast_payload.get("cast") if isinstance(cast_payload, dict) else []
    locations = locations_payload.get("locations") if isinstance(locations_payload, dict) else []
    props = props_payload.get("props") if isinstance(props_payload, dict) else []
    return {
        "cast": cast if isinstance(cast, list) else [],
        "locations": locations if isinstance(locations, list) else [],
        "props": props if isinstance(props, list) else [],
        "summary": _camel_summary(summary_payload if isinstance(summary_payload, dict) else {}),
        "warnings": _unique_warnings(cast_payload, locations_payload, props_payload, summary_payload),
        "artifactPaths": {
            "cast": "bible/bible_cast.json",
            "locations": "bible/bible_locations.json",
            "props": "bible/bible_props.json",
            "summary": "bible/bible_summary.json",
        },
    }


def _build_outline_scene_packs(project_dir: Path) -> list[dict[str, Any]]:
    manifest = load_json(project_dir / "scene_packs" / "manifest.json", {})
    scene_packs = manifest.get("scene_packs") if isinstance(manifest, dict) else {}
    beat_order = manifest.get("beat_order") if isinstance(manifest, dict) else []
    scene_order = manifest.get("scene_order") if isinstance(manifest, dict) else []
    if not isinstance(scene_packs, dict):
        return []
    ordered_ids = beat_order if isinstance(beat_order, list) and beat_order else scene_order
    if not isinstance(ordered_ids, list) or not ordered_ids:
        ordered_ids = list(scene_packs.keys())

    out: list[dict[str, Any]] = []
    for beat_id in ordered_ids:
        rel_dir = scene_packs.get(beat_id)
        if not isinstance(rel_dir, str) or not rel_dir:
            continue
        scene_dir = project_dir / rel_dir
        contract = load_json(scene_dir / "scene_contract.json", {})
        staging = load_json(scene_dir / "staging_sequence.json", {})
        summary = load_json(scene_dir / "summary.json", {})
        dialogue = load_json(scene_dir / "dialogue_by_speaker.json", {})
        if not isinstance(contract, dict):
            contract = {}
        if not isinstance(staging, dict):
            staging = {}
        if not isinstance(summary, dict):
            summary = {}
        canonical_beat_id = str(contract.get("beat_id") or contract.get("scene_id") or beat_id)
        out.append(
            {
                "beatId": canonical_beat_id,
                "sceneId": canonical_beat_id,
                "sceneNumber": _safe_int(contract.get("scene_number"), len(out) + 1),
                "title": str(contract.get("title") or ""),
                "summary": str(summary.get("summary") or "").strip(),
                "contract": contract,
                "stagingSequence": staging.get("beats") if isinstance(staging.get("beats"), dict) else {},
                "dialogueBySpeaker": dialogue if isinstance(dialogue, dict) else {},
                "positionBlockPlan": contract.get("position_block_plan") if isinstance(contract.get("position_block_plan"), dict) else {},
                "artifactPaths": {
                    "sceneContract": f"{rel_dir}/scene_contract.json",
                    "stagingSequence": f"{rel_dir}/staging_sequence.json",
                    "summary": f"{rel_dir}/summary.json",
                    "dialogueBySpeaker": f"{rel_dir}/dialogue_by_speaker.json",
                },
            }
        )
    return out


def _location_name_map_from_bible(bible: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in bible.get("locations") or []:
        if not isinstance(item, dict):
            continue
        loc_id = str(item.get("location_id") or item.get("id") or "").strip()
        name = str(item.get("name") or item.get("display_name") or "").strip()
        if loc_id and name:
            out[loc_id] = name
    return out


def _parse_outline_tag_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    return fields


def _parse_outline_slash_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    if not text:
        return fields
    for match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text,
        re.DOTALL,
    ):
        key = match.group(1).strip()
        value = re.sub(r"\s+", " ", match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


def _outline_block_after_tag(markdown: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DIALOGUE|DIALGOUE|DLG|ADDITION_JUSTIFICATION):",
        markdown[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + match.start() if match else len(markdown)
    return markdown[start_index:end_index]


def _outline_frame_child_block_after_tag(markdown: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DLG|ADDITION_JUSTIFICATION):",
        markdown[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + match.start() if match else len(markdown)
    return markdown[start_index:end_index]


def _merge_outline_main_fields(fields: dict[str, str], raw: str, block: str) -> dict[str, str]:
    parent_text = raw + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", block or "", flags=re.DOTALL)
    merged = dict(fields)
    for key, value in _parse_outline_slash_fields(parent_text).items():
        merged.setdefault(key, value)
    return merged


def _parse_outline_embedded_fields(block: str, names: tuple[str, ...]) -> list[dict[str, str]]:
    if not block:
        return []
    group_alt = "|".join(re.escape(name) for name in names)
    out: list[dict[str, str]] = []
    for match in re.finditer(rf"\[\s*//:\s*(?:{group_alt})\b(?P<body>.*?)\]", block, re.IGNORECASE | re.DOTALL):
        fields = _parse_outline_slash_fields(match.group("body"))
        if fields:
            out.append(fields)
    return out


def _outline_frame_dialogue_line(fields: dict[str, str]) -> str:
    for key in ("line", "dialogue", "dialogue_text", "text", "raw_line"):
        value = re.sub(r"\s+", " ", str(fields.get(key) or "")).strip()
        if value and value.lower() not in {"none", "false", "0", "no", "silent"}:
            return value
    return ""


def _outline_frame_dialogue_records(markdown: str, frame_end_index: int) -> list[dict[str, str]]:
    block = _outline_frame_child_block_after_tag(markdown, frame_end_index)
    matches = list(re.finditer(r"^///DIA(?:LOGUE|LGOUE):\s*(.*)$", block, re.MULTILINE | re.IGNORECASE))
    records: list[dict[str, str]] = []
    for index, match in enumerate(matches):
        raw = match.group(1)
        child_end = matches[index + 1].start() if index + 1 < len(matches) else len(block)
        owned = block[match.end():child_end]
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, owned)
        line = _outline_frame_dialogue_line(fields)
        if not line:
            continue
        cast_id = str(fields.get("cast_id") or fields.get("cast") or "").strip()
        speaker = str(fields.get("speaker") or fields.get("name") or "").strip()
        records.append({
            "speaker": speaker,
            "castId": cast_id,
            "line": line,
            "performanceNote": str(fields.get("performance_note") or fields.get("perf") or fields.get("delivery") or "").strip(),
        })
    return records


def _outline_frame_dialogue_text(records: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for record in records:
        line = str(record.get("line") or "").strip()
        if not line:
            continue
        speaker = str(record.get("speaker") or "").strip()
        lines.append(f"{speaker}: {line}" if speaker else line)
    return "\n".join(lines).strip()


def _outline_csv(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _outline_bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "dlg", "dialogue", "spoken"}


def _outline_cam(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip().lower()
    if "→" in raw:
        raw = raw.split("→", 1)[0].strip()
    if "->" in raw:
        raw = raw.split("->", 1)[0].strip()
    aliases = {"overhead": "above", "top": "above", "high": "above", "ground": "low", "floor": "low"}
    choices = ("north", "south", "east", "west", "above", "low")
    for token in re.split(r"[^a-z]+", raw):
        candidate = aliases.get(token, token)
        if candidate in choices:
            return candidate
    return choices[fallback_index % len(choices)]


def _outline_scene_blocks(markdown: str) -> list[tuple[str, str, int]]:
    matches = list(re.finditer(r"^///(?:BEAT|SCENE):\s*(.*)$", markdown, re.MULTILINE))
    blocks: list[tuple[str, str, int]] = []
    for index, match in enumerate(matches):
        fields = _parse_outline_tag_fields(match.group(1))
        scene_id = fields.get("id") or f"scene_{index + 1:02d}"
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(markdown)
        blocks.append((scene_id, markdown[match.end():block_end], index + 1))
    return blocks


def _outline_section_text(scene_block: str, section_name: str) -> str:
    active = False
    collected: list[str] = []
    section_pattern = re.compile(
        r"^(?:#+\s*)?\*\*\s*(summary|beats|cast|location|props|setting)\b",
        re.IGNORECASE,
    )
    for raw_line in scene_block.splitlines():
        stripped = raw_line.strip()
        heading = section_pattern.match(stripped)
        if heading:
            if active:
                break
            active = heading.group(1).lower() == section_name.lower()
            continue
        if not active:
            continue
        if (
            stripped.startswith("///FRAME:")
            or stripped.startswith("///BEAT:")
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///BEAT_STAGING:")
            or stripped.startswith("///SCENE_STAGING:")
        ):
            break
        collected.append(raw_line)
    return "\n".join(collected).strip()


def _outline_summary_conditions(markdown: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for scene_id, block, _number in _outline_scene_blocks(markdown):
        summary_text = _outline_section_text(block, "summary")
        if not summary_text:
            continue
        fields = {"entry": "", "exit": ""}
        current_key = ""
        for raw_line in summary_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = re.match(r"^(entry(?:\s+conditions)?|exit(?:\s+conditions)?)\s*[:=-]\s*(.*)$", line, re.IGNORECASE)
            if match:
                current_key = "entry" if match.group(1).lower().startswith("entry") else "exit"
                fields[current_key] = " ".join(part for part in (fields[current_key], match.group(2).strip()) if part)
                continue
            if current_key:
                fields[current_key] = " ".join(part for part in (fields[current_key], line) if part)
        if fields["entry"] or fields["exit"]:
            out[scene_id] = fields
    return out


def _legacy_outline_beat_lines(scene_block: str) -> list[str]:
    active = False
    beats: list[str] = []
    for line in scene_block.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if re.match(r"^(?:#+\s*)?(?:\*\*)?beats\b", lower) or lower == "beats:":
            active = True
            continue
        if active and (
            re.match(r"^(?:#+\s*)?(?:\*\*)?(dialogue|exit|continuity|visual|summary|cast|location|props|setting)\b", lower)
            or stripped.startswith("///BEAT:")
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///BEAT_STAGING:")
            or stripped.startswith("///SCENE_STAGING:")
        ):
            break
        if active and re.match(r"^\d+\.\s+", stripped):
            beats.append(stripped)
    return beats


def _parse_outline_frames(markdown: str) -> dict[str, list[dict[str, Any]]]:
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for scene_id, block, _number in _outline_scene_blocks(markdown):
        frames: list[dict[str, Any]] = []
        for match in re.finditer(r"^///FRAME:\s*(.*)$", block, re.MULTILINE):
            raw = match.group(1)
            fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, _outline_block_after_tag(block, match.end()))
            dialogue_records = _outline_frame_dialogue_records(block, match.end())
            dialogue_text = _outline_frame_dialogue_text(dialogue_records) or fields.get("dialogue") or fields.get("dialogue_gist") or ""
            try:
                local_frame = int(fields.get("local_frame") or fields.get("frame") or len(frames) + 1)
            except (TypeError, ValueError):
                local_frame = len(frames) + 1
            cast_tokens = _outline_csv(fields.get("cast") or fields.get("visible_cast") or "")
            frames.append({
                "localFrame": max(1, local_frame),
                "description": fields.get("description") or fields.get("action") or fields.get("beat") or fields.get("summary") or "",
                "camera": _outline_cam(fields.get("camera") or fields.get("cam") or fields.get("camera_direction"), len(frames)),
                "shotTypeTag": fields.get("shot_type_tag") or fields.get("shot") or "",
                "locationId": fields.get("location") or fields.get("loc") or "",
                "cast": [token.split(":", 1)[0].strip() for token in cast_tokens if token.strip()],
                "castVariants": {
                    token.split(":", 1)[0].strip(): token.split(":", 1)[1].strip()
                    for token in cast_tokens
                    if ":" in token and token.split(":", 1)[0].strip()
                },
                "props": _outline_csv(fields.get("props") or fields.get("prop") or ""),
                "hasDialogue": _outline_bool(fields.get("has_dialogue")) or str(dialogue_text or "").strip().lower() not in {"", "none", "false", "0", "no"},
                "dialogue": dialogue_text,
                "dialogueLines": dialogue_records,
                "blocking": fields.get("blocking") or fields.get("position") or "",
                "source": "stage1_frame",
            })
        if not frames:
            for beat in _legacy_outline_beat_lines(block):
                m = re.match(r"^(\d+)\.\s*(?:\[camera:\s*([^\]]+)\]\s*)?(.*)$", beat, re.I)
                if not m:
                    continue
                frames.append({
                    "localFrame": int(m.group(1)),
                    "description": (m.group(3) or "").strip(),
                    "camera": _outline_cam(m.group(2) or "", len(frames)),
                    "shotTypeTag": "",
                    "locationId": "",
                    "cast": [],
                    "castVariants": {},
                    "props": [],
                    "hasDialogue": bool(re.search(r"\b(says|asks|answers|tells|whispers|shouts|speaks|dialogue)\b", m.group(3) or "", re.I)),
                    "dialogue": "",
                    "dialogueLines": [],
                    "blocking": "",
                    "source": "legacy_beat",
                })
        if frames:
            by_scene[scene_id] = sorted(frames, key=lambda item: _safe_int(item.get("localFrame"), 0))
    return by_scene


def _shot_direction_summary(shot_description: str) -> str:
    """Compact camera tag ("wide · eye_level · static") from the graph's
    machine-facing shot_description direction prompt.

    The prompt carries the directing contract as `key: value` segments
    joined with "; " (parser/core.py contract_lines). Legacy graphs used
    "|"-separated segments with the shot type first; fall back to that,
    then to the first ";"-segment when it reads as a bare value.
    """
    if not shot_description:
        return ""
    fields: dict[str, str] = {}
    for segment in shot_description.split(";"):
        key, sep, value = segment.strip().partition(":")
        if sep and value.strip() and re.fullmatch(r"[a-z][a-z _]{1,30}", key.strip()):
            fields.setdefault(key.strip(), value.strip())
    summary = " · ".join(
        part for part in (fields.get("shot"), fields.get("angle"), fields.get("movement")) if part
    )
    if summary:
        return summary
    head = shot_description.split("|", 1)[0].strip()
    if "|" in shot_description and len(head) <= 60:
        return head
    head = shot_description.split(";", 1)[0].strip()
    return head if len(head) <= 60 else ""


def _graph_outline_frames_by_beat(graph: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    frames = graph.get("frames") if isinstance(graph.get("frames"), dict) else {}
    frame_order = graph.get("frame_order") if isinstance(graph.get("frame_order"), list) else list(frames.keys())
    out: dict[str, list[dict[str, Any]]] = {}
    local_counts: dict[str, int] = {}
    for fallback_index, frame_id in enumerate(frame_order, start=1):
        frame = frames.get(str(frame_id)) if isinstance(frames, dict) else None
        if not isinstance(frame, dict):
            continue
        beat_id = str(frame.get("parent_beat_id") or frame.get("scene_id") or "beat_01").strip()
        local_counts[beat_id] = local_counts.get(beat_id, 0) + 1
        local_frame = local_counts[beat_id]
        cast_visible = [item for item in (frame.get("cast_visible") or []) if isinstance(item, dict)]
        prop_visible = [item for item in (frame.get("prop_visible") or []) if isinstance(item, dict)]
        cast_ids = [
            str(item.get("cast_id") or "").strip()
            for item in cast_visible
            if str(item.get("cast_id") or "").strip()
        ] or [str(item).strip() for item in (frame.get("cast_ids") or []) if str(item).strip()]
        prop_ids = [
            str(item.get("prop_id") or "").strip()
            for item in prop_visible
            if str(item.get("prop_id") or "").strip()
        ] or [str(item).strip() for item in (frame.get("prop_ids") or []) if str(item).strip()]
        dialogue_lines = _frame_dialogue_records_from_graph(frame, graph)
        dialogue_text = _outline_frame_dialogue_text(dialogue_lines)
        shot_description = str(frame.get("shot_description") or "").strip()
        background_visual = str(frame.get("background_visual_description") or "").strip()
        action_summary = str(frame.get("action_summary") or "").strip()
        narrative_beat = str(frame.get("narrative_beat") or frame.get("source_text") or "").strip()
        shot_summary = _shot_direction_summary(shot_description)
        blocking_parts = [
            str(item.get("interaction_document") or "").strip()
            for item in cast_visible
            if str(item.get("interaction_document") or "").strip()
        ]
        out.setdefault(beat_id, []).append({
            "localFrame": local_frame,
            "frameId": str(frame.get("frame_id") or frame_id),
            # `shot_description` on the graph node is the machine-facing
            # direction prompt (composition values + directing `key: value`
            # pairs joined with "; "). The card-facing `description` must be
            # the human line; the full prompt stays in `shotDescription` for
            # the expandable direction view.
            "description": action_summary or narrative_beat or background_visual or shot_description,
            "camera": shot_summary,
            "shotTypeTag": shot_summary,
            "shotDescription": shot_description,
            "actionSummary": action_summary,
            "narrativeBeat": narrative_beat,
            "backgroundVisualDescription": background_visual,
            "sfxDescription": str(frame.get("sfx_description") or "").strip(),
            "atmosphericSoundDescription": str(frame.get("atmospheric_sound_description") or "").strip(),
            "lighting": str(frame.get("lighting") or "").strip(),
            "emotion": str(frame.get("emotion") or "").strip(),
            "locationId": str(frame.get("location_id") or "").strip(),
            "cast": cast_ids,
            "castVisible": cast_visible,
            "castVariants": {
                str(item.get("cast_id") or "").strip(): str(item.get("state") or "").strip()
                for item in cast_visible
                if str(item.get("cast_id") or "").strip() and str(item.get("state") or "").strip()
            },
            "props": prop_ids,
            "propVisible": prop_visible,
            "hasDialogue": bool(dialogue_lines),
            "dialogue": dialogue_text,
            "dialogueLines": dialogue_lines,
            "blocking": "; ".join(blocking_parts),
            "source": "graph_frame",
            "sequence": _safe_int(frame.get("sequence_index"), fallback_index - 1) + 1,
        })
    return out


def _outline_entity_cards_from_graph(graph: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    cast_cards: list[dict[str, Any]] = []
    locations_cards: list[dict[str, Any]] = []
    prop_cards: list[dict[str, Any]] = []

    cast = graph.get("cast") if isinstance(graph.get("cast"), dict) else {}
    for cast_id, node in cast.items():
        if not isinstance(node, dict):
            continue
        identity = node.get("identity") if isinstance(node.get("identity"), dict) else {}
        variants: list[dict[str, Any]] = []
        state_variants = node.get("state_variants") if isinstance(node.get("state_variants"), dict) else {}
        for tag, variant in state_variants.items():
            if not isinstance(variant, dict):
                continue
            variants.append({
                "name": variant.get("name") or str(tag).replace("_", " "),
                "stateTag": variant.get("state_tag") or tag,
                "description": variant.get("description") or "",
                "clothing": variant.get("clothing") or "",
                "top": variant.get("top") or "",
                "bottom": variant.get("bottom") or "",
                "headwear": variant.get("headwear") or "",
                "footwear": variant.get("footwear") or "",
                "accessory": variant.get("accessory") or "",
                "condition": variant.get("condition") or "",
            })
        cast_cards.append({
            "id": str(cast_id),
            "name": node.get("name") or node.get("display_name") or cast_id,
            "age": identity.get("age_descriptor") or "",
            "description": node.get("story_summary") or "",
            "head": identity.get("head") or "",
            "eyes": identity.get("eyes") or "",
            "hair": identity.get("hair") or "",
            "face": identity.get("face") or "",
            "skin": identity.get("skin") or "",
            "build": identity.get("build") or "",
            "stature": identity.get("stature") or "",
            "upperbody": identity.get("upperbody") or "",
            "lowerbody": identity.get("lowerbody") or "",
            "variants": variants,
            "focusType": "cast",
            "editSectionType": "cast",
            "editEntityId": str(cast_id),
        })

    locations = graph.get("locations") if isinstance(graph.get("locations"), dict) else {}
    sublocations = graph.get("sublocations") if isinstance(graph.get("sublocations"), dict) else {}
    sub_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sub_id, sub in sublocations.items():
        if not isinstance(sub, dict):
            continue
        parent_id = str(sub.get("parent_location_id") or "").strip()
        if not parent_id:
            continue
        sub_by_parent[parent_id].append({
            "id": str(sub_id),
            "name": sub.get("name") or sub_id,
            "description": sub.get("description") or "",
            "size": sub.get("size") or "",
            "structures": sub.get("structures") or "",
            "appearance": sub.get("appearance") or "",
            "views": sub.get("views") or "",
        })
    for loc_id, node in locations.items():
        if not isinstance(node, dict):
            continue
        parent = str(node.get("parent_location_id") or "").strip()
        if parent:
            sub_by_parent[parent].append({
                "id": str(loc_id),
                "name": node.get("name") or loc_id,
                "description": node.get("description") or "",
                "size": node.get("size") or "",
                "structures": node.get("structures") or "",
                "appearance": node.get("appearance") or "",
                "views": node.get("views") or "",
            })
            continue
        locations_cards.append({
            "id": str(loc_id),
            "name": node.get("name") or loc_id,
            "description": node.get("description") or "",
            "size": node.get("size") or "",
            "structures": node.get("structures") or "",
            "appearance": node.get("appearance") or "",
            "views": node.get("views") or "",
            "northfacing": node.get("northfacing") or "",
            "southfacing": node.get("southfacing") or "",
            "eastfacing": node.get("eastfacing") or "",
            "westfacing": node.get("westfacing") or "",
            "sublocations": sub_by_parent.get(str(loc_id), []),
            "focusType": "location",
            "editSectionType": "location",
            "editEntityId": str(loc_id),
        })

    props = graph.get("props") if isinstance(graph.get("props"), dict) else {}
    for prop_id, node in props.items():
        if not isinstance(node, dict):
            continue
        variants = []
        state_variants = node.get("state_variants") if isinstance(node.get("state_variants"), dict) else {}
        for tag, variant in state_variants.items():
            if isinstance(variant, dict):
                variants.append({
                    "name": variant.get("name") or tag,
                    "stateTag": variant.get("state_tag") or tag,
                    "description": variant.get("description") or "",
                    "appearance": variant.get("appearance") or "",
                    "use": variant.get("use") or variant.get("operation") or "",
                })
        prop_cards.append({
            "id": str(prop_id),
            "name": node.get("name") or prop_id,
            "description": node.get("description") or "",
            "appearance": node.get("appearance") or "",
            "use": node.get("use") or "",
            "variants": variants,
            "focusType": "prop",
            "editSectionType": "prop",
            "editEntityId": str(prop_id),
        })

    return {"cast": cast_cards, "locations": locations_cards, "props": prop_cards}


def _outline_entity_cards(markdown: str) -> dict[str, list[dict[str, Any]]]:
    cast: list[dict[str, Any]] = []
    locations: list[dict[str, Any]] = []
    props: list[dict[str, Any]] = []
    location_dirs: dict[str, list[dict[str, str]]] = defaultdict(list)

    for match in re.finditer(r"^///LOCATION_DIR:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, _outline_block_after_tag(markdown, match.end()))
        loc_id = fields.get("id") or fields.get("location") or ""
        if loc_id:
            location_dirs[loc_id].append({
                "direction": fields.get("direction") or "",
                "description": fields.get("description") or "",
                "features": fields.get("features") or "",
            })

    for match in re.finditer(r"^///CAST:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        state_tags = [tag for tag in _outline_csv(fields.get("state_tags") or "") if tag and tag != "base"]
        embedded_variants = _parse_outline_embedded_fields(block, ("variants", "variant"))
        variant_cards = [{"name": tag, "stateTag": tag} for tag in state_tags]
        for variant in embedded_variants:
            name = variant.get("name") or variant.get("state_tag") or variant.get("tag") or ""
            if not name:
                continue
            variant_cards.append({
                "name": name,
                "stateTag": variant.get("state_tag") or variant.get("tag") or name,
                "age": variant.get("age") or "",
                "appearance": variant.get("appearance") or variant.get("description") or variant.get("wardrobe") or "",
                "hair": variant.get("hair") or "",
                "eye": variant.get("eye") or variant.get("eyes") or "",
                "build": variant.get("build") or "",
            })
        cast.append({
            "id": fields.get("id") or "",
            "name": fields.get("name") or fields.get("id") or "",
            "age": fields.get("age") or "",
            "appearance": fields.get("appearance") or fields.get("wardrobe") or fields.get("clothing") or "",
            "hair": fields.get("hair") or "",
            "eye": fields.get("eye") or fields.get("eyes") or "",
            "build": fields.get("build") or "",
            "variants": variant_cards,
            "focusType": "cast",
            "editSectionType": "cast",
            "editEntityId": fields.get("id") or "",
        })

    raw_locations: list[dict[str, Any]] = []
    for match in re.finditer(r"^///LOCATION:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        loc_id = fields.get("id") or ""
        embedded_sublocations = _parse_outline_embedded_fields(block, ("sublocations", "sublocation", "variants", "variant"))
        raw_locations.append({
            "id": loc_id,
            "name": fields.get("name") or loc_id,
            "description": fields.get("description") or fields.get("appearance") or fields.get("structures") or "",
            "directionalViews": location_dirs.get(loc_id, []),
            "parent": fields.get("parent") or "",
            "focusType": "location",
            "editSectionType": "location",
            "editEntityId": loc_id,
            "sublocations": [
                {
                    "id": item.get("id") or item.get("location_id") or "",
                    "name": item.get("name") or "",
                    "description": item.get("description") or item.get("appearance") or "",
                    "directionalViews": item.get("directional_views") or item.get("directionalViews") or "",
                }
                for item in embedded_sublocations
                if item.get("name")
            ],
        })
    locations_by_id = {str(item.get("id") or ""): item for item in raw_locations}
    for item in raw_locations:
        parent = str(item.get("parent") or "")
        if parent and parent in locations_by_id:
            locations_by_id[parent].setdefault("sublocations", []).append(item)
        elif not parent:
            locations.append(item)

    for match in re.finditer(r"^///PROP:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        embedded_variants = _parse_outline_embedded_fields(block, ("variants", "variant"))
        props.append({
            "id": fields.get("id") or "",
            "name": fields.get("name") or fields.get("id") or "",
            "appearance": fields.get("appearance") or fields.get("description") or "",
            "operation": fields.get("operation") or fields.get("function") or fields.get("significance") or "",
            "variants": embedded_variants,
            "focusType": "prop",
            "editSectionType": "prop",
            "editEntityId": fields.get("id") or "",
        })

    return {"cast": cast, "locations": locations, "props": props}


def _build_outline_sections(
    markdown: str,
    scenes: list[dict[str, Any]],
    bible: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    entity_cards = _outline_entity_cards(markdown)
    graph_entity_cards = _outline_entity_cards_from_graph(graph or {})
    for key in ("cast", "locations", "props"):
        if graph_entity_cards.get(key):
            entity_cards[key] = graph_entity_cards[key]
    summary = bible.get("summary") if isinstance(bible.get("summary"), dict) else {}
    summary_by_scene = _outline_summary_conditions(markdown)
    summary_items: list[dict[str, Any]] = []
    beat_items: list[dict[str, Any]] = []

    def _focus_sentence(value: Any) -> str:
        return str(value or "none").strip().rstrip(".") or "none"

    for scene in scenes:
        scene_id = str(scene.get("id") or "").strip()
        scene_number = _safe_int(scene.get("number"), len(summary_items) + 1)
        scene_title = str(scene.get("title") or scene.get("heading") or scene_id or f"Scene {scene_number}").strip()
        conditions = summary_by_scene.get(scene_id) or {}
        entry = str(conditions.get("entry") or scene.get("entryConditions") or "").strip()
        exit_value = str(conditions.get("exit") or scene.get("exitConditions") or "").strip()
        if entry or exit_value:
            summary_items.append({
                "id": f"{scene_id}:summary" if scene_id else f"scene_{scene_number:02d}:summary",
                "sceneId": scene_id,
                "sceneNumber": scene_number,
                "focusName": f"Scene {scene_number} Summary",
                "entry": entry,
                "exit": exit_value,
                "focusType": "scene",
                "editSectionType": "scene_spec",
                "editEntityId": scene_id,
                "focusContext": f"Scene summary for {scene_title}. Entry: {_focus_sentence(entry)}. Exit: {_focus_sentence(exit_value)}.",
            })
        # Script / outline section: one item per narrative beat (not camera frame).
        # Frame leaves stay on storyboard; script UI is Scene → Beats.
        frames = [f for f in (scene.get("frames") or []) if isinstance(f, dict)]
        what_happens = str(
            scene.get("whatHappens") or scene.get("line") or ""
        ).strip()
        # Prefer true prose; ignore setting-only description shells.
        desc = str(scene.get("description") or "").strip()
        if not what_happens and desc and not desc.lower().startswith("location:"):
            # Keep description if it isn't just "evening Location: X"
            if "Location:" in desc and len(desc) < 48 and not any(
                ch in desc for ch in (".", "!", "?")
            ):
                pass
            else:
                what_happens = desc
        if not what_happens and frames:
            head = frames[0]
            what_happens = str(
                head.get("actionSummary")
                or head.get("narrativeBeat")
                or head.get("description")
                or ""
            ).strip()
        cast_ids = scene.get("characters") if isinstance(scene.get("characters"), list) else []
        prop_ids = scene.get("propsPresent") if isinstance(scene.get("propsPresent"), list) else []
        if not cast_ids and frames:
            merged: list[str] = []
            for frame in frames:
                for cid in frame.get("cast") or []:
                    token = str(cid).strip()
                    if token and token not in merged:
                        merged.append(token)
            cast_ids = merged
        if not prop_ids and frames:
            merged_p: list[str] = []
            for frame in frames:
                for pid in frame.get("props") or []:
                    token = str(pid).strip()
                    if token and token not in merged_p:
                        merged_p.append(token)
            prop_ids = merged_p
        dialogue_lines: list[Any] = []
        if isinstance(scene.get("dialogueGist"), list):
            for gist in scene.get("dialogueGist") or []:
                if isinstance(gist, dict):
                    dialogue_lines.append(
                        {
                            "speaker": gist.get("cast_id") or gist.get("speaker") or "",
                            "line": gist.get("gist") or gist.get("line") or gist.get("text") or "",
                            "tone": gist.get("tone") or "",
                        }
                    )
        if not dialogue_lines:
            for frame in frames:
                for line in frame.get("dialogueLines") or []:
                    if isinstance(line, dict):
                        dialogue_lines.append(line)
        dialogue = str(scene.get("dialogue") or "").strip()
        if not dialogue:
            # type: ignore[arg-type] — records may be loosely typed dicts
            dialogue = _outline_frame_dialogue_text(
                [line for line in dialogue_lines if isinstance(line, dict)]
            )
        beat_id = str(scene.get("beatId") or scene_id or f"beat_{scene_number:03d}")
        parent_scene_id = str(scene.get("sceneId") or scene_id or beat_id).strip()
        chapter_title = str(scene.get("sceneTitle") or "").strip() or scene_title
        # Prefer beat-level prose; never promote frame description as the lead when beat has body.
        if not what_happens:
            what_happens = str(scene.get("proseSpan") or scene.get("prose_span") or "").strip()
        beat_items.append({
            "id": beat_id,
            "sceneId": parent_scene_id,
            "sceneTitle": chapter_title,
            "sceneNumber": scene_number,
            "beatId": beat_id,
            "beatTimeOfDay": scene.get("timeOfDay") or "",
            "beatPrimaryLocation": scene.get("location") or scene.get("locationId") or "",
            "beatCastPresent": cast_ids,
            "beatPropsPresent": prop_ids,
            "name": f"Beat · {scene.get('title') or beat_id}",
            "title": scene.get("title") or scene_title,
            "beatIntent": scene.get("beatIntent") or "",
            "entryState": scene.get("entryState") or entry,
            "exitState": scene.get("exitState") or exit_value,
            "whatHappens": what_happens,
            "description": what_happens,
            "narrativeBeat": what_happens,
            "actionSummary": what_happens,
            "proseSpan": str(scene.get("proseSpan") or scene.get("prose_span") or "")[:800],
            "locationId": scene.get("location") or scene.get("locationId") or "",
            "cast": cast_ids,
            "props": prop_ids,
            "hasDialogue": bool(dialogue_lines) or bool(dialogue),
            "dialogue": dialogue if dialogue.lower() not in {"none", "false", "0", "no"} else "",
            "dialogueLines": dialogue_lines,
            "cameraCount": len(frames) or _safe_int(scene.get("estimatedFrames"), 0),
            "focusType": "outline_beat",
            # Keep scene_spec for Studio chat edit contracts; entity is the beat id.
            "editSectionType": "scene_spec",
            "editEntityId": beat_id,
            "focusContext": (
                f"Scene {chapter_title or parent_scene_id} beat {beat_id}: "
                f"intent={scene.get('beatIntent') or 'none'}; "
                f"what_happens={what_happens or 'none'}; "
                f"entry={_focus_sentence(entry)}; exit={_focus_sentence(exit_value)}; "
                f"cast={', '.join(str(item) for item in cast_ids) or 'none'}."
            ),
        })
    return [
        {
            "title": "Summary",
            "kind": "summary",
            "items": summary_items,
        },
        {
            "title": "Scenes",
            "kind": "beats",  # keep kind for API compat; items are scene/beat narrative shells
            "items": beat_items,
        },
        {"title": "Cast", "kind": "cast", "items": entity_cards.get("cast") or bible.get("cast") or []},
        {"title": "Location", "kind": "locations", "items": entity_cards.get("locations") or bible.get("locations") or []},
        {"title": "Props", "kind": "props", "items": entity_cards.get("props") or bible.get("props") or []},
        {
            "title": "Setting",
            "kind": "setting",
            "items": [{
                "worldDescription": summary.get("foundationExcerpt") or summary.get("storyPremise") or "",
                "year": "",
                "technologyLevel": "",
                "principles": summary.get("thematicThroughLines") or [],
                "focusType": "setting",
                "editSectionType": "story_foundation",
                "editEntityId": "story_foundation",
            }],
        },
    ]


def _scene_items_from_scene_packs(scene_packs: list[dict[str, Any]], bible: dict[str, Any]) -> list[dict[str, Any]]:
    location_names = _location_name_map_from_bible(bible)
    items: list[dict[str, Any]] = []
    for pack in scene_packs:
        contract = pack.get("contract") if isinstance(pack.get("contract"), dict) else {}
        location_id = str(contract.get("location_id") or "")
        frame_budget = contract.get("frame_budget")
        estimated_frames = _safe_int(frame_budget, 0)
        items.append(
            {
                "id": str(pack.get("sceneId") or contract.get("scene_id") or f"scene_{len(items) + 1:02d}"),
                "number": _safe_int(pack.get("sceneNumber") or contract.get("scene_number"), len(items) + 1),
                "heading": str(contract.get("title") or pack.get("sceneId") or ""),
                "title": str(contract.get("title") or ""),
                "description": str(pack.get("summary") or ""),
                "location": location_names.get(location_id, location_id),
                "locationId": location_id,
                "characters": list(contract.get("cast_present") or []),
                "propsPresent": list(contract.get("props_present") or []),
                "estimatedFrames": estimated_frames,
                "timeOfDay": contract.get("time_of_day") or None,
                "intExt": contract.get("int_ext") or "",
                "entryConditions": None,
                "exitConditions": None,
                "continuityNotes": None,
                "scenePack": pack,
            }
        )
    return items


def _beat_narrative_text(beat: dict[str, Any], *, title: str = "") -> str:
    """Script/outline card body: prefer real story prose over thin headings."""
    title_s = (title or str(beat.get("title") or "")).strip()
    what = str(beat.get("what_happens") or beat.get("line") or beat.get("summary") or "").strip()
    prose = str(beat.get("prose_span") or beat.get("source_span") or "").strip()
    line = str(beat.get("line") or "").strip()

    def _clean(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()

    what_c, prose_c, line_c = _clean(what), _clean(prose), _clean(line)
    title_l = title_s.lower()

    def _thin(text: str) -> bool:
        if not text:
            return True
        t = text.lower()
        if title_l and (t == title_l or (t.startswith(title_l) and len(text) < len(title_s) + 24)):
            return True
        if re.match(r"^chapter\s+\d+", t) and len(text) < 80:
            return True
        return len(text) < 36

    def _strip_heading_prefix(text: str) -> str:
        t = (text or "").strip()
        if not t:
            return t
        m = re.match(
            r"^(Chapter\s+\d+(?:\s*[:.—-]\s*[A-Za-z0-9][\w'’& -]{0,48})?)"
            r"(?:\s{2,}|\s*[\n\r]+\s*)(.+)$",
            t,
            flags=re.I | re.S,
        )
        if m and len(m.group(1)) <= 64 and len(m.group(2).strip()) >= 36:
            return m.group(2).strip()
        m2 = re.match(
            r"^(Chapter\s+\d+\s*[:.—-]\s*"
            r"[A-Z][\w'’&-]*(?:\s+[A-Z][\w'’&-]*){0,3})\s+"
            r"((?:The|A|An|Day|It|She|He|They|We|I|But|Then|[“\"‘']).+)$",
            t,
        )
        if m2 and len(m2.group(1)) <= 64 and len(m2.group(2).strip()) >= 36:
            return m2.group(2).strip()
        core = re.sub(r"\s*[·•]\s*beat\s+\d+\s*$", "", title_s, flags=re.I).strip()
        for prefix in (title_s, core):
            if prefix and len(prefix) >= 4 and t.lower().startswith(prefix.lower()):
                rest = t[len(prefix) :].lstrip(" :.—-\t")
                if len(rest) >= 36:
                    return rest
        return t

    if not _thin(what_c):
        return what_c[:600]
    if not _thin(line_c) and line_c != what_c:
        return line_c[:600]
    if prose_c:
        return _strip_heading_prefix(prose_c)[:600]
    return what_c or line_c or title_s


def _is_scene_shell_beat(beat_id: str, beat: dict[str, Any]) -> bool:
    """True for chapter/scene shells stored in the beats registry (not true beats)."""
    kind = str(beat.get("node_kind") or "").strip().lower()
    if kind == "scene":
        return True
    if kind in {"beat", "true_beat", "event"}:
        return False
    parent = str(beat.get("parent_scene_id") or "").strip()
    if parent and parent != beat_id:
        return False
    if str(beat_id).startswith("scene_"):
        return True
    return False


def _build_skeleton_plan(project_dir: Path) -> dict[str, Any]:
    graph = _graph_data(project_dir)
    beats = graph.get("beats") if isinstance(graph.get("beats"), dict) else {}
    beat_order = graph.get("beat_order") if isinstance(graph.get("beat_order"), list) else []
    legacy_scenes = graph.get("scenes") or {}
    legacy_scene_order = graph.get("scene_order") or sorted(legacy_scenes.keys())
    locations = _graph_registry(graph, "locations")
    skeleton_markdown = read_text(project_dir / "creative_output" / "outline_skeleton.md")
    if not skeleton_markdown.strip():
        skeleton_markdown = read_text(project_dir / "creative_output" / "manifest.md")
    # Prefer full hermetic manifest for spine extract when skeleton is a projection.
    manifest_markdown = read_text(project_dir / "creative_output" / "manifest.md")
    bible = _build_outline_bible(project_dir)
    scene_packs = _build_outline_scene_packs(project_dir)
    scene_pack_by_id = {str(pack.get("beatId") or pack.get("sceneId") or ""): pack for pack in scene_packs}
    outline_frames_by_scene = _parse_outline_frames(skeleton_markdown)
    graph_frames_by_beat = _graph_outline_frames_by_beat(graph)
    if graph_frames_by_beat:
        outline_frames_by_scene = graph_frames_by_beat

    items: list[dict[str, Any]] = []
    if beats:
        ordered_beat_ids = [str(item) for item in beat_order if str(item) in beats] or list(beats.keys())
        # Script/outline cards are true beats only — never scene shells or bare frames.
        true_beat_ids = [
            bid
            for bid in ordered_beat_ids
            if isinstance(beats.get(bid), dict) and not _is_scene_shell_beat(bid, beats[bid])
        ]
        if not true_beat_ids:
            # v1 dual-read: every beat is scene-shaped; keep flat list.
            true_beat_ids = ordered_beat_ids
        # Stable chapter indices from shell order in beat_order
        scene_number_by_id: dict[str, int] = {}
        for bid in ordered_beat_ids:
            node = beats.get(bid) if isinstance(beats.get(bid), dict) else {}
            if node and _is_scene_shell_beat(bid, node) and bid not in scene_number_by_id:
                scene_number_by_id[bid] = len(scene_number_by_id) + 1
        for beat_id in true_beat_ids:
            beat = beats.get(beat_id) if isinstance(beats.get(beat_id), dict) else {}
            location_id = str(beat.get("primary_location") or "").strip()
            location_node = locations.get(location_id, {})
            location_name = location_node.get("name") or location_id or ""
            frames_for_beat = outline_frames_by_scene.get(str(beat_id), [])
            entry = str(
                beat.get("entry_state")
                or beat.get("entry_conditions")
                or ""
            ).strip()
            exit_s = str(
                beat.get("exit_state")
                or beat.get("exit_conditions")
                or ""
            ).strip()
            title = str(beat.get("title") or "").strip()
            what_happens = _beat_narrative_text(beat, title=title)
            if not what_happens and frames_for_beat:
                # Last resort only — script UI should not lead with camera shells.
                head = frames_for_beat[0] if isinstance(frames_for_beat[0], dict) else {}
                what_happens = str(
                    head.get("actionSummary")
                    or head.get("narrativeBeat")
                    or head.get("description")
                    or ""
                ).strip()
            setting_line = " ".join(
                part
                for part in [
                    str(beat.get("time_of_day") or "").strip(),
                    f"Location: {location_name}" if location_name else "",
                ]
                if part
            )
            parent_scene = str(
                beat.get("parent_scene_id") or beat.get("scene_id") or beat_id
            ).strip()
            shell = beats.get(parent_scene) if parent_scene in beats else {}
            scene_title = ""
            if isinstance(shell, dict) and _is_scene_shell_beat(parent_scene, shell):
                scene_title = str(shell.get("title") or "").strip()
            if parent_scene not in scene_number_by_id:
                scene_number_by_id[parent_scene] = len(scene_number_by_id) + 1
            scene_number = scene_number_by_id[parent_scene]
            items.append(
                {
                    "id": beat_id,
                    "beatId": beat_id,
                    # Group under chapter/scene shell when present
                    "sceneId": parent_scene,
                    "sceneTitle": scene_title,
                    "sceneNumber": scene_number,
                    "number": scene_number,
                    "heading": title or beat_id,
                    "title": title,
                    "description": what_happens or setting_line,
                    "whatHappens": what_happens,
                    "proseSpan": str(beat.get("prose_span") or "")[:800],
                    "line": str(beat.get("line") or "").strip(),
                    "location": location_name,
                    "locationId": location_id,
                    "characters": list(beat.get("cast_present") or []),
                    "propsPresent": list(beat.get("props_present") or []),
                    "estimatedFrames": len(frames_for_beat) or len(beat.get("frame_ids") or []),
                    "timeOfDay": beat.get("time_of_day") or None,
                    "intExt": "",
                    "entryConditions": entry or None,
                    "exitConditions": exit_s or None,
                    "entryState": entry,
                    "exitState": exit_s,
                    "beatIntent": str(
                        beat.get("beat_intent") or beat.get("scene_intent") or ""
                    ).strip(),
                    "dialogueGist": list(beat.get("dialogue_gist") or []),
                    "continuityNotes": None,
                    "scenePack": scene_pack_by_id.get(str(beat_id)),
                    "frames": frames_for_beat,
                    "focusType": "outline_beat",
                }
            )

    if not items:
        for scene_id in legacy_scene_order:
            scene = legacy_scenes.get(scene_id) or {}
            beat_id = str(scene.get("beat_id") or scene_id)
            location_id = scene.get("location_id")
            location_node = locations.get(str(location_id or ""), {})
            location_name = location_node.get("name") or location_id or ""
            scene_pack = scene_pack_by_id.get(str(scene_id))
            pack_summary = str((scene_pack or {}).get("summary") or "").strip()
            pack_contract = (scene_pack or {}).get("contract") if isinstance((scene_pack or {}).get("contract"), dict) else {}
            entry = str(
                scene.get("entry_state")
                or scene.get("entry_conditions")
                or ""
            ).strip()
            exit_s = str(
                scene.get("exit_state")
                or scene.get("exit_conditions")
                or ""
            ).strip()
            items.append(
                {
                    "id": scene_id,
                    "beatId": beat_id,
                    "sceneId": beat_id,
                    "number": scene.get("scene_number") or len(items) + 1,
                    "heading": scene.get("scene_heading") or scene.get("title") or scene_id,
                    "title": scene.get("title") or "",
                    "description": pack_summary or scene.get("emotional_arc") or entry or scene.get("title") or "",
                    "location": location_name,
                    "locationId": location_id or "",
                    "characters": list(scene.get("cast_present") or []),
                    "propsPresent": list(scene.get("props_present") or []),
                    "estimatedFrames": _safe_int(scene.get("frame_count"), _safe_int(pack_contract.get("frame_budget"), len(scene.get("frame_ids") or []))),
                    "timeOfDay": scene.get("time_of_day") or None,
                    "intExt": scene.get("int_ext") or "",
                    "entryConditions": entry or None,
                    "exitConditions": exit_s or None,
                    "entryState": entry,
                    "exitState": exit_s,
                    "beatIntent": str(
                        scene.get("scene_intent") or scene.get("beat_intent") or ""
                    ).strip(),
                    "continuityNotes": scene.get("continuity_notes") or None,
                    "scenePack": scene_pack,
                    "frames": outline_frames_by_scene.get(str(scene_id), []),
                }
            )

    # Fallback: Phase 1 review happens before graphing; Scene Packs are the
    # authoritative structured outline in that window.
    if not items:
        items = _scene_items_from_scene_packs(scene_packs, bible) or _parse_scene_drafts(project_dir)
        for item in items:
            item["frames"] = outline_frames_by_scene.get(str(item.get("id") or ""), [])

    # Q4: advisory narrative gate packet (spine + entry/exit findings + wardrobe).
    narrative_gate: dict[str, Any] = {}
    try:
        from pipeline.graph.narrative_tracking import (
            apply_narrative_fields_to_scene_items,
            build_outline_gate_packet,
        )

        narrative_gate = build_outline_gate_packet(
            graph=graph if graph else None,
            scenes=items,
            manifest_text=manifest_markdown or skeleton_markdown,
        )
        items = apply_narrative_fields_to_scene_items(items, narrative_gate)
    except Exception:  # noqa: BLE001 — gate must never break skeleton plan
        narrative_gate = {
            "storySpine": {"logline": "", "arc": [], "throughline": ""},
            "beats": [],
            "narrativeFindings": [],
            "wardrobeFindings": [],
            "advisoryCount": 0,
            "blocking": False,
            "error": "narrative_gate_build_failed",
        }

    outline_sections = _build_outline_sections(skeleton_markdown, items, bible, graph)
    # Surface spine + findings as first-class outline sections for Studio consumers.
    spine = narrative_gate.get("storySpine") if isinstance(narrative_gate.get("storySpine"), dict) else {}
    findings = list(narrative_gate.get("narrativeFindings") or [])
    outline_sections = [
        {
            "title": "Story Spine",
            "kind": "story_spine",
            "items": [
                {
                    "logline": spine.get("logline") or "",
                    "arc": list(spine.get("arc") or []),
                    "throughline": spine.get("throughline") or "",
                    "focusType": "story_spine",
                }
            ],
        },
        {
            "title": "Narrative findings",
            "kind": "narrative_findings",
            "items": findings,
        },
        *outline_sections,
    ]

    # G-H1: Scenes → Beats → Cameras tree + Gate A/B read model (dual-read).
    outline_tree: dict[str, Any] = {
        "graphSchemaVersion": 1,
        "levels": ["scene", "beat", "camera"],
        "sceneCount": 0,
        "beatCount": 0,
        "cameraCount": 0,
        "scenes": [],
        "gateB": {
            "status": "pending",
            "approvedAt": None,
            "worldVersion": None,
            "spatialMode": "none",
            "warnings": [],
            "label": "Gate B — full graph",
        },
        "hasThreeLevels": True,
    }
    try:
        from pipeline.graph.outline_tree import build_outline_tree

        if graph:
            outline_tree = build_outline_tree(graph, project_dir=project_dir)
        elif items:
            # Pre-graph scene packs: one virtual beat per scene, cameras from frames.
            pack_scenes: list[dict[str, Any]] = []
            for index, item in enumerate(items, start=1):
                scene_id = str(item.get("id") or f"scene_{index:02d}")
                frames = item.get("frames") if isinstance(item.get("frames"), list) else []
                cameras = []
                for fi, frame in enumerate(frames, start=1):
                    if not isinstance(frame, dict):
                        continue
                    cameras.append(
                        {
                            "id": str(frame.get("frameId") or f"{scene_id}:frame_{fi}"),
                            "kind": "camera",
                            "frameId": str(frame.get("frameId") or f"{scene_id}:frame_{fi}"),
                            "localFrame": int(frame.get("localFrame") or fi),
                            "rank": int(frame.get("localFrame") or fi),
                            "title": str(frame.get("description") or f"Camera {fi}")[:80],
                            "description": str(frame.get("description") or ""),
                            "shotType": str(frame.get("shotTypeTag") or ""),
                            "cameraFacing": "",
                            "sceneId": scene_id,
                            "parentBeatId": f"{scene_id}__primary",
                            "actFrame": {
                                "status": "none",
                                "povPath": "",
                                "planPath": "",
                                "actFramePath": "",
                                "storageKey": "",
                                "hasPovPreview": False,
                            },
                        }
                    )
                pack_scenes.append(
                    {
                        "id": scene_id,
                        "kind": "scene",
                        "sceneId": scene_id,
                        "number": int(item.get("number") or index),
                        "title": str(item.get("title") or item.get("heading") or scene_id),
                        "sceneIntent": str(item.get("beatIntent") or ""),
                        "entryState": str(item.get("entryState") or item.get("entryConditions") or ""),
                        "exitState": str(item.get("exitState") or item.get("exitConditions") or ""),
                        "timeOfDay": item.get("timeOfDay"),
                        "locationId": str(item.get("locationId") or ""),
                        "castPresent": list(item.get("characters") or []),
                        "beatCount": 1,
                        "cameraCount": len(cameras),
                        "gateA": {
                            "status": "pending",
                            "approvedAt": None,
                            "mapcogScopeStatus": "none",
                            "mapcogScopeRef": "",
                            "warnings": [],
                            "autoS0": False,
                        },
                        "beats": [
                            {
                                "id": f"{scene_id}__primary",
                                "kind": "beat",
                                "beatId": f"{scene_id}__primary",
                                "number": 1,
                                "title": "Primary beat",
                                "virtual": True,
                                "parentSceneId": scene_id,
                                "beatIntent": str(item.get("beatIntent") or ""),
                                "entryState": str(
                                    item.get("entryState") or item.get("entryConditions") or ""
                                ),
                                "exitState": str(
                                    item.get("exitState") or item.get("exitConditions") or ""
                                ),
                                "timeOfDay": item.get("timeOfDay"),
                                "locationId": str(item.get("locationId") or ""),
                                "castPresent": list(item.get("characters") or []),
                                "cameraCount": len(cameras),
                                "cameras": cameras,
                            }
                        ],
                    }
                )
            outline_tree = {
                "graphSchemaVersion": 1,
                "levels": ["scene", "beat", "camera"],
                "sceneCount": len(pack_scenes),
                "beatCount": len(pack_scenes),
                "cameraCount": sum(int(s.get("cameraCount") or 0) for s in pack_scenes),
                "scenes": pack_scenes,
                "gateB": outline_tree["gateB"],
                "hasThreeLevels": True,
            }
    except Exception:  # noqa: BLE001 — tree must never break skeleton plan
        outline_tree["error"] = "outline_tree_build_failed"

    return {
        "scenes": items,
        "totalScenes": len(items),
        "estimatedDuration": max(0, len(items) * 8),
        "markdown": skeleton_markdown,
        "outlineSections": outline_sections,
        "summary": bible.get("summary") or {},
        "bible": bible,
        "scenePacks": scene_packs,
        # Q4 gate surface (camelCase for Studio)
        "storySpine": spine,
        "narrativeFindings": findings,
        "wardrobeFindings": list(narrative_gate.get("wardrobeFindings") or []),
        "narrativeAdvisoryCount": int(narrative_gate.get("advisoryCount") or 0),
        "narrativeGateBlocking": False,
        # G-H1 ontology tree + spatial gates
        "outlineTree": outline_tree,
        "spatialGates": {
            "gateB": outline_tree.get("gateB") or {},
            "levels": outline_tree.get("levels") or ["scene", "beat", "camera"],
        },
    }
