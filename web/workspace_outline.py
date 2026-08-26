"""Workspace outline / atom_outline plan helpers (Story Atom stages 1–4)."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from pipeline.storyatom.outline_artifacts import ATOM_OUTLINE_PHASE_NAMES
from web.workspace_graph_data import load_workspace_graph_data as _graph_data
from web.workspace_state import load_json, read_text
from web.workspace_dialogue import _frame_dialogue_records_from_graph, dedupe_dialogue_records
from web.workspace_utils import _graph_registry, _safe_int

LOGGER = logging.getLogger(__name__)

_NARRATIVE_ID_RE = re.compile(r"^nar_[a-z0-9_]+$", re.IGNORECASE)


def _humanize_narrative_id(narrative_id: str) -> str:
    """Turn nar_escape_route into 'Escape Route' — never show the raw id."""
    text = str(narrative_id or "").strip()
    if text.lower().startswith("nar_"):
        text = text[4:]
    text = text.replace("_", " ").strip()
    return text.title() if text else "Narrative"


def _narrative_title_and_description(item: dict[str, Any], narrative_id: str) -> tuple[str, str]:
    """Resolve outline-card header + body for a story narrative.

    Prefer explicit title/name. Older Story Atom translates joined
    ``title: synopsis`` into description only — split that when needed.
    Never fall back to the raw ``nar_*`` machine id as the card header.
    """
    title = str(item.get("title") or item.get("name") or "").strip()
    description = str(
        item.get("description") or item.get("summary") or item.get("synopsis") or ""
    ).strip()

    if (not title or _NARRATIVE_ID_RE.match(title)) and description and ": " in description:
        head, tail = description.split(": ", 1)
        head, tail = head.strip(), tail.strip()
        if head and tail and not _NARRATIVE_ID_RE.match(head):
            title, description = head, tail

    if not title or _NARRATIVE_ID_RE.match(title):
        title = _humanize_narrative_id(narrative_id)

    return title, description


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
    graph_payload = _graph_data(project_dir)
    graph = graph_payload.get("graph_v5") if isinstance(graph_payload.get("graph_v5"), dict) else {}

    try:
        from pipeline.storyatom.authored import outline_projection

        authored = outline_projection(project_dir)
    except Exception:  # noqa: BLE001 - outline must survive a bad sandbox
        authored = None
    if authored:
        graph = {
            "cast": authored.get("cast") or graph.get("cast") or [],
            "locations": authored.get("locations") or graph.get("locations") or [],
            "props": authored.get("props") or graph.get("props") or [],
            "story": {
                "synopsis": authored.get("synopsis") or "",
                "narratives": authored.get("narratives") or [],
            },
            "scenes": authored.get("containers") or graph.get("scenes") or [],
        }

    # Canonical Story Atom registries are authoritative after stage 1. Keep the
    # bible files as a compatibility cache, but repair the read model from the
    # authored graph when a vendor run wrote an older or partial bible.
    if isinstance(graph.get("cast"), list) and graph.get("cast"):
        cast = graph["cast"]
    if isinstance(graph.get("locations"), list) and graph.get("locations"):
        locations = graph["locations"]
    if isinstance(graph.get("props"), list) and graph.get("props"):
        props = graph["props"]

    summary_source = summary_payload if isinstance(summary_payload, dict) else {}
    story = graph.get("story") if isinstance(graph.get("story"), dict) else {}
    scenes = [item for item in graph.get("scenes") or [] if isinstance(item, dict)]
    entity_counts = summary_source.get("entity_counts") if isinstance(summary_source.get("entity_counts"), dict) else {}
    # Same rule as the entity registries above, applied to the story prose:
    # the graph wins and the bible is the fallback. It used to be inverted here
    # -- `summary_source.get("story_premise")` first -- so a graph edit to the
    # story node was shadowed by a stale bible file that nothing rewrites.
    #
    # That is what made a synopsis edit look like it silently failed: Morpheus
    # correctly reported "the story synopsis picked up the new rig name" and
    # the Studio kept rendering the old one, because the Studio was reading the
    # cache and the agent had written the truth. An edit the user cannot see is
    # indistinguishable from an edit that never happened.
    story_prose = (
        story.get("synopsis")
        or story.get("premise")
        or story.get("logline")
        or story.get("summary")
        or ""
    )
    summary_source = {
        **summary_source,
        "foundation_excerpt": story_prose or summary_source.get("foundation_excerpt") or "",
        "story_premise": story_prose or summary_source.get("story_premise") or "",
        "arc_summary": story.get("arc") or summary_source.get("arc_summary") or "",
        "scene_count": summary_source.get("scene_count") or len(scenes),
        "scene_titles": summary_source.get("scene_titles")
        or [
            str(item.get("title") or item.get("scene_id") or "").strip()
            for item in sorted(scenes, key=lambda item: int(item.get("ordinal") or 0))
        ],
        "entity_counts": {
            "cast": entity_counts.get("cast") or len(cast or []),
            "locations": entity_counts.get("locations") or len(locations or []),
            "props": entity_counts.get("props") or len(props or []),
        },
    }
    narrative_edges: dict[str, dict[str, list[str]]] = {}
    for scene in scenes:
        narrative_id = str(scene.get("narrative_id") or "").strip()
        if not narrative_id:
            continue
        edge = narrative_edges.setdefault(
            narrative_id,
            {"scene_ids": [], "cast_ids": [], "location_ids": [], "prop_ids": []},
        )
        edge["scene_ids"].append(str(scene.get("scene_id") or ""))
        for field, edge_key in (
            ("cast_ids", "cast_ids"),
            ("location_ids", "location_ids"),
            ("prop_ids", "prop_ids"),
        ):
            edge[edge_key].extend(str(value) for value in scene.get(field) or [] if str(value).strip())

    def unique(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    narratives = []
    for item in story.get("narratives") or []:
        if not isinstance(item, dict):
            continue
        narrative_id = str(item.get("narrative_id") or item.get("id") or "").strip()
        if not (narrative_id or item.get("title") or item.get("name") or item.get("description")):
            continue
        edge = narrative_edges.get(
            narrative_id,
            {"scene_ids": [], "cast_ids": [], "location_ids": [], "prop_ids": []},
        )
        cast_ids = unique([*(str(value) for value in item.get("cast_ids") or []), *edge["cast_ids"]])
        location_ids = unique([*(str(value) for value in item.get("location_ids") or []), *edge["location_ids"]])
        prop_ids = unique([*(str(value) for value in item.get("prop_ids") or []), *edge["prop_ids"]])
        title, description = _narrative_title_and_description(item, narrative_id)
        narratives.append(
            {
                "id": narrative_id,
                "title": title,
                "description": description,
                "eventIds": [str(event_id) for event_id in item.get("event_ids") or [] if str(event_id).strip()],
                "sceneIds": unique([*(str(value) for value in item.get("scene_ids") or []), *edge["scene_ids"]]),
                "castIds": cast_ids,
                "locationIds": location_ids,
                "propIds": prop_ids,
                "entityIds": unique([*cast_ids, *location_ids, *prop_ids]),
            }
        )
    return {
        "cast": cast if isinstance(cast, list) else [],
        "locations": locations if isinstance(locations, list) else [],
        "props": props if isinstance(props, list) else [],
        "summary": _camel_summary(summary_source),
        "narratives": narratives,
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


def _outline_scene_projection(
    frames: list[dict[str, Any]],
    *,
    start: Any = "",
    end: Any = "",
    entity_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Produce the card-facing scene flow without changing the source artifact."""
    events = [
        str(frame.get("actionSummary") or frame.get("narrativeBeat") or frame.get("description") or "").strip()
        for frame in frames
    ]
    events = [event for event in events if event]
    dialogue: dict[str, str] | None = None
    for frame in frames:
        for record in frame.get("dialogueLines") or []:
            if not isinstance(record, dict):
                continue
            text = str(record.get("line") or record.get("text") or record.get("dialogue") or "").strip()
            if text:
                dialogue = {
                    "speaker": str(record.get("speaker") or record.get("castId") or record.get("speaker_id") or "Dialogue").strip(),
                    "text": text,
                }
                break
        if dialogue is None:
            text = str(frame.get("dialogue") or "").strip()
            if text:
                dialogue = {"speaker": "Dialogue", "text": text}
        if dialogue is not None:
            break
    return {
        "start": str(start or (events[0] if events else "")).strip() or None,
        "events": events[:5],
        "end": str(end or (events[-1] if events else "")).strip() or None,
        "presentEntityIds": list(dict.fromkeys(item for item in (entity_ids or []) if item)),
        "dialogueExcerpt": dialogue,
    }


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


def _panel_dialogue_lines(sa: Any, panel: Any) -> list[dict[str, Any]]:
    """Replace each panel ``dlg_`` / ``dlgx_`` id with the spoken line.

    The Script tab reads ``dialogueLines`` on the panel card. The page
    node does not own lettering — the panel does.
    """
    by_cid = {
        str(row.get("cid") or "").strip(): row
        for row in sa.dialogue()
        if str(row.get("cid") or "").strip()
    }
    cast_names = {
        str(row.get("cid") or "").strip(): str(row.get("name") or row.get("display_name") or "").strip()
        for row in sa.cast()
        if str(row.get("cid") or "").strip()
    }
    lines: list[dict[str, Any]] = []
    seen: set[str] = set()
    for dialogue_id in panel.dialogue_ids or ():
        token = str(dialogue_id or "").strip()
        if not token or token in seen:
            continue
        seen.add(token)
        row = by_cid.get(token) or {}
        text = ""
        for key in ("line", "text", "speech", "content"):
            text = str(row.get(key) or "").strip()
            if text:
                break
        if not text:
            continue
        speaker_id = str(
            row.get("speaker") or row.get("speaker_id") or row.get("cast_id") or ""
        ).strip()
        speaker = str(
            row.get("speaker_display")
            or row.get("speaker_name")
            or cast_names.get(speaker_id)
            or ""
        ).strip()
        lines.append(
            {
                "dialogueId": token,
                "speaker": speaker or speaker_id or "Dialogue",
                "text": text,
                "line": text,
                "performanceDirection": str(
                    row.get("delivery") or row.get("tone") or ""
                ).strip(),
            }
        )
    return lines


def _comic_panel_outline_items(project_dir: Path) -> list[dict[str, Any]]:
    """Page → panel cards for the Script tab, same shape as scene → beat.

    A comic authors no beats. ShotListView only reads ``outlineSections``
    kind=beats, so without these items the Script tab prints
    "Script structure is being prepared" even when every panel exists.
    """
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
    except Exception:  # noqa: BLE001 - outline must still return
        return []
    if not sa.ready:
        return []
    pages = sa.pages()
    if not pages or not sa.panels():
        return []

    items: list[dict[str, Any]] = []
    for page_index, page in enumerate(pages, start=1):
        page_id = str(page.get("cid") or "").strip()
        page_number = int(page.get("number") or page.get("ordinal") or page_index)
        for panel_index, panel in enumerate(sa.panels_for_page(page_id), start=1):
            fields = panel.fields or {}
            refs = sa.frame_reference_ids(panel)
            cast_ids = [
                str(entry.get("cast_id") or "").strip()
                for entry in refs.get("cast") or []
                if str(entry.get("cast_id") or "").strip()
            ]
            if not cast_ids:
                cast_ids = [str(item).strip() for item in (panel.subjects or []) if str(item).strip()]
            prop_ids = [str(item).strip() for item in (refs.get("props") or []) if str(item).strip()]
            description = str(
                fields.get("description")
                or fields.get("composition")
                or fields.get("staging")
                or panel.image_prompt
                or ""
            ).strip()
            location_id = str(panel.location_id or fields.get("location") or "").strip()
            dialogue_lines = _panel_dialogue_lines(sa, panel)
            items.append(
                {
                    "id": panel.cid,
                    "sceneId": page_id,
                    "sceneNumber": page_number,
                    "beatId": panel.cid,
                    "isBeat": False,
                    "isPanel": True,
                    "name": f"Page {page_number} · Panel {panel_index}",
                    "localFrame": panel_index,
                    "description": description,
                    "actionSummary": description,
                    "locationId": location_id,
                    "cast": cast_ids,
                    "props": prop_ids,
                    "hasDialogue": bool(dialogue_lines),
                    "dialogue": (
                        str(dialogue_lines[0].get("line") or dialogue_lines[0].get("text") or "")
                        if dialogue_lines
                        else ""
                    ),
                    "dialogueLines": dialogue_lines,
                    "castStates": [
                        {
                            "entityId": str(entry.get("cast_id") or ""),
                            "stateId": str(entry.get("state_id") or ""),
                        }
                        for entry in refs.get("cast") or []
                        if str(entry.get("state_id") or "").strip()
                    ],
                    "focusType": "panel",
                    "editSectionType": "page",
                    "editEntityId": page_id,
                }
            )
    return items


def _attach_comic_panel_beats(
    sections: list[dict[str, Any]],
    project_dir: Path,
) -> list[dict[str, Any]]:
    """Fill an empty beats section with page-ordered panels."""
    beats = next((section for section in sections if section.get("kind") == "beats"), None)
    if beats and beats.get("items"):
        return sections
    items = _comic_panel_outline_items(project_dir)
    if not items:
        return sections
    if beats is None:
        sections.insert(
            1,
            {"title": "Panels", "kind": "beats", "items": items},
        )
        return sections
    beats["title"] = "Panels"
    beats["items"] = items
    return sections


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
                "focusName": f"Beat {scene_number} Summary",
                "entry": entry,
                "exit": exit_value,
                "focusType": "beat",
                "editSectionType": "scene_spec",
                "editEntityId": scene_id,
                "focusContext": f"Beat summary for {scene_title}. Entry: {_focus_sentence(entry)}. Exit: {_focus_sentence(exit_value)}.",
            })
        for frame in scene.get("frames") or []:
            if not isinstance(frame, dict):
                continue
            local_frame = _safe_int(frame.get("localFrame"), len(beat_items) + 1)
            beat_id = str(frame.get("beatId") or frame.get("frameId") or scene_id).strip()
            frame_id = (
                f"{scene_id}:beat_{local_frame}"
                if frame.get("isBeat") and scene_id
                else f"scene_{scene_number:02d}:beat_{local_frame}"
                if frame.get("isBeat")
                else f"{scene_id}:frame_{local_frame}"
                if scene_id
                else f"scene_{scene_number:02d}:frame_{local_frame}"
            )
            cast_ids = frame.get("cast") if isinstance(frame.get("cast"), list) else []
            prop_ids = frame.get("props") if isinstance(frame.get("props"), list) else []
            dialogue = str(frame.get("dialogue") or "").strip()
            dialogue_lines = dedupe_dialogue_records(
                frame.get("dialogueLines") if isinstance(frame.get("dialogueLines"), list) else []
            )
            # Prefer structured lines for the collapsed dialogue field so Script
            # cards do not re-parse a joined speaker string into extra turns.
            if dialogue_lines:
                first = dialogue_lines[0]
                dialogue = str(
                    first.get("line") or first.get("text") or first.get("dialogue") or dialogue
                ).strip()
            beat_items.append({
                "id": frame_id,
                "sceneId": scene_id,
                "sceneNumber": scene_number,
                "beatId": beat_id,
                "beatOrdinal": _safe_int(frame.get("beatOrdinal"), local_frame),
                "isBeat": bool(frame.get("isBeat")),
                "candidateFrameIds": frame.get("candidateFrameIds") if isinstance(frame.get("candidateFrameIds"), list) else [],
                "frameCount": _safe_int(frame.get("frameCount"), 0),
                "beatTimeOfDay": scene.get("timeOfDay") or "",
                "beatPrimaryLocation": scene.get("location") or scene.get("locationId") or "",
                "beatCastPresent": scene.get("characters") if isinstance(scene.get("characters"), list) else [],
                "beatPropsPresent": scene.get("propsPresent") if isinstance(scene.get("propsPresent"), list) else [],
                "name": (
                    f"Scene {scene_number} · Beat {local_frame}"
                    if frame.get("isBeat")
                    else f"Beat {scene_number} · Frame {local_frame}"
                ),
                "localFrame": local_frame,
                "description": frame.get("description") or "",
                "camera": frame.get("camera") or "",
                "shotTypeTag": frame.get("shotTypeTag") or "",
                "shotDescription": frame.get("shotDescription") or "",
                "actionSummary": frame.get("actionSummary") or "",
                "narrativeBeat": frame.get("narrativeBeat") or "",
                "locationId": frame.get("locationId") or "",
                "sublocationId": frame.get("sublocationId") or "",
                "narrativeIds": frame.get("narrativeIds") if isinstance(frame.get("narrativeIds"), list) else [],
                "narratives": frame.get("narratives") if isinstance(frame.get("narratives"), list) else [],
                "castStates": frame.get("castStates") if isinstance(frame.get("castStates"), list) else [],
                "propStates": frame.get("propStates") if isinstance(frame.get("propStates"), list) else [],
                "cast": cast_ids,
                "castVariants": frame.get("castVariants") if isinstance(frame.get("castVariants"), dict) else {},
                "props": prop_ids,
                "hasDialogue": bool(dialogue_lines) or bool(frame.get("hasDialogue")),
                "dialogue": dialogue if dialogue.lower() not in {"none", "false", "0", "no"} else "",
                "dialogueLines": dialogue_lines,
                "blocking": frame.get("blocking") or "",
                "source": str(frame.get("source") or "").strip(),
                "focusType": "beat" if frame.get("isBeat") else "outline_frame",
                "editSectionType": "scene_spec",
                "editEntityId": scene_id,
                "focusContext": (
                    (
                        f"Beat {local_frame} in {scene_title}: "
                        if frame.get("isBeat")
                        else f"Stage 1 frame in {scene_title}: local_frame={local_frame}; "
                    )
                    + f"description={frame.get('description') or 'none'}; camera={frame.get('camera') or 'unspecified'}; "
                    f"shot={frame.get('shotTypeTag') or 'unspecified'}; cast={', '.join(str(item) for item in cast_ids) or 'none'}; "
                    f"props={', '.join(str(item) for item in prop_ids) or 'none'}; dialogue={dialogue or 'none'}."
                ),
            })
    return [
        {
            "title": "Summary",
            "kind": "summary",
            "items": summary_items,
        },
        {
            "title": "Beats",
            "kind": "beats",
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
                **_outline_scene_projection(
                    [],
                    start=contract.get("entry_conditions") or contract.get("scene_start"),
                    end=contract.get("exit_conditions") or contract.get("scene_end"),
                    entity_ids=[*(contract.get("cast_present") or []), *(contract.get("props_present") or []), location_id],
                ),
            }
        )
    return items


def _atom_outline_markdown(project_dir: Path) -> str:
    """Prefer atom_outline.md (Story Atom 1–4), then legacy outline_skeleton.md."""
    for relative in (
        "creative_output/atom_outline.md",
        "creative_output/outline_skeleton.md",
        "creative_output/manifest.md",
    ):
        text = read_text(project_dir / relative)
        if str(text or "").strip():
            return text
    return ""


_MANIFEST_SECTION = re.compile(r"^///([A-Za-z_]\w*)\s*$")
_MANIFEST_SUBSECTION = re.compile(r"^//:([A-Za-z_]\w*)\s*$")
_MANIFEST_FIELD = re.compile(r"^/:(.+)$")


def _manifest_field(raw: str) -> tuple[str, list[str], str]:
    """Split one ``/:`` line into (key, reference ids, scalar value).

    The grammar packs three things into one form::

        /:name=Archive                                  key + value
        /:cast_present::cast_nova                       key + ref
        /:dialogue::cast_nova=This lock remembers me.   key + ref + value
        /:cast_visible::cast_nova::frame_center=opens   key + refs + value

    Only the final segment may carry ``=``; everything between the key and it
    is a machine id.
    """
    segments = raw.split("::")
    key = segments[0].strip()
    refs: list[str] = []
    value = ""
    if len(segments) == 1:
        if "=" in key:
            key, value = key.split("=", 1)
            key, value = key.strip(), value.strip()
    else:
        for segment in segments[1:]:
            if "=" in segment:
                ref, value = segment.split("=", 1)
                ref, value = ref.strip(), value.strip()
                if ref:
                    refs.append(ref)
            elif segment.strip():
                refs.append(segment.strip())
    return key, refs, value


def _parse_manifest_registries(markdown: str) -> dict[str, Any]:
    """Read the ``///Section`` manifest into the registries the beat cards need.

    Projects authored before graph-v5 carry their whole outline in
    ``creative_output/manifest.md`` and no ``graph/narrative_graph*.json``.
    Without this the beats registry came back empty, the beat branch below
    never ran, and the Outline tab rendered zero cards with nothing logged --
    the same silent-empty-surface failure the graph readers keep hitting.
    """
    records: dict[str, list[dict[str, Any]]] = {}
    section = ""
    subsection = ""
    current: dict[str, Any] | None = None
    sub_current: dict[str, Any] | None = None

    def _push(bucket: str, record: dict[str, Any]) -> None:
        records.setdefault(bucket, []).append(record)

    for line in (markdown or "").splitlines():
        line = line.strip()
        if not line:
            continue
        match = _MANIFEST_SECTION.match(line)
        if match:
            section, subsection = match.group(1).lower(), ""
            current, sub_current = None, None
            continue
        match = _MANIFEST_SUBSECTION.match(line)
        if match:
            subsection, sub_current = match.group(1).lower(), None
            continue
        match = _MANIFEST_FIELD.match(line)
        if not match or not section:
            continue

        key, refs, value = _manifest_field(match.group(1))
        target_is_sub = bool(subsection)

        if key == "id":
            record: dict[str, Any] = {"id": value or (refs[0] if refs else "")}
            if target_is_sub:
                sub_current = record
                if current is not None:
                    current.setdefault(subsection, []).append(record)
            else:
                current, sub_current = record, None
                _push(section, record)
            continue

        record = sub_current if target_is_sub else current
        if record is None:
            continue
        if refs:
            existing = record.setdefault(key, [])
            if isinstance(existing, list):
                existing.extend(ref for ref in refs if ref not in existing)
            if value:
                record.setdefault(f"{key}_values", {})[refs[0]] = value
        else:
            record[key] = value
    return records


def _manifest_outline_sources(markdown: str) -> tuple[dict, list, dict, dict]:
    """Project the manifest registries into (beats, beat_order, locations, frames)."""
    records = _parse_manifest_registries(markdown)
    if not records.get("beats"):
        return {}, [], {}, {}

    locations = {
        str(item.get("id") or ""): {"name": item.get("name") or item.get("id") or ""}
        for item in records.get("locations") or []
        if item.get("id")
    }

    beats: dict[str, Any] = {}
    beat_order: list[str] = []
    frames_by_beat: dict[str, list[dict[str, Any]]] = {}

    for item in records.get("beats") or []:
        beat_id = str(item.get("id") or "").strip()
        if not beat_id:
            continue
        primary = item.get("primary_location")
        beats[beat_id] = {
            "title": item.get("title") or "",
            "time_of_day": item.get("time_of_day") or "",
            "cast_present": list(item.get("cast_present") or []),
            "props_present": list(item.get("props_present") or []),
            "primary_location": (primary[0] if isinstance(primary, list) and primary else primary) or "",
        }
        beat_order.append(beat_id)

        frames: list[dict[str, Any]] = []
        for index, raw_frame in enumerate(item.get("frames") or []):
            location = raw_frame.get("location")
            dialogue_values = raw_frame.get("dialogue_values") or {}
            frames.append(
                {
                    "id": raw_frame.get("id") or f"{beat_id}_f{index + 1}",
                    "localFrame": index + 1,
                    "actionSummary": raw_frame.get("action_summary") or "",
                    "description": raw_frame.get("action_summary") or "",
                    "locationId": (location[0] if isinstance(location, list) and location else location) or "",
                    "cast": list(raw_frame.get("cast_visible") or []),
                    "dialogueLines": [
                        {"speaker": speaker, "line": text}
                        for speaker, text in dialogue_values.items()
                        if str(text or "").strip()
                    ],
                }
            )
        frames_by_beat[beat_id] = frames

    return beats, beat_order, locations, frames_by_beat


def storyatom_sandbox_dir(project_dir: Path) -> Path | None:
    """The Story Atom sandbox for this project, if one has been intaken.

    Story Atom writes one sandbox per project under ``story_atom/<sa_id>/``.
    The id is minted by the vendor, so it is discovered rather than derived.
    """
    root = Path(project_dir) / "story_atom"
    if not root.is_dir():
        return None
    candidates = [
        child
        for child in root.iterdir()
        if child.is_dir() and (child / "graph" / "project_graph.json").is_file()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path / "graph" / "project_graph.json").stat().st_mtime)


def build_story_brief(project_dir: Path) -> dict[str, Any]:
    """Read the Outline's story fields straight off the Story Atom graph.

    Nothing here re-authors: Story Atom already wrote the synopsis, the
    narrative spine, the themes, the aesthetic register and the chronicle, and
    ships a rehydrated copy of each with names in place of machine ids. This
    surfaces them. An unreadable or absent sandbox returns an empty brief and
    logs, rather than pretending the project has no story.
    """
    sandbox = storyatom_sandbox_dir(project_dir)
    if sandbox is None:
        return {}
    try:
        from pipeline.storyatom.v15_graph import load_project_graph, project_story_brief

        graph = load_project_graph(sandbox)
        if not graph:
            LOGGER.info("story_brief_graph_unreadable sandbox=%s", sandbox)
            return {}
        return project_story_brief(graph)
    except Exception as exc:  # noqa: BLE001 - the Outline must still render
        LOGGER.warning(
            "story_brief_projection_failed sandbox=%s error=%s: %s",
            sandbox,
            type(exc).__name__,
            exc,
        )
        return {}


def _socket_rows(surface: dict[str, Any] | None, socket_id: str) -> list[dict[str, Any]]:
    value = ((surface or {}).get("values") or {}).get(socket_id)
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _socket_outline_bible(
    outline_surface: dict[str, Any],
    entity_surface: dict[str, Any],
    script_surface: dict[str, Any],
) -> dict[str, Any]:
    values = outline_surface.get("values") or {}
    synopsis = [
        str(values.get(socket_id) or "").strip()
        for socket_id in (
            "outline.synopsis.premise",
            "outline.synopsis.follows",
            "outline.synopsis.turnsOn",
            "outline.synopsis.changes",
            "outline.synopsis.costs",
            "outline.synopsis.endsOn",
        )
    ]
    synopsis = [item for item in synopsis if item]
    scenes = _socket_rows(script_surface, "script.scenes")
    themes = _socket_rows(outline_surface, "outline.themes")
    cast = _socket_rows(entity_surface, "entities.cast.items")
    locations = [
        *_socket_rows(entity_surface, "entities.locations.items"),
        *_socket_rows(entity_surface, "entities.sublocations.items"),
    ]
    props = _socket_rows(entity_surface, "entities.props.items")
    return {
        "cast": cast,
        "locations": locations,
        "props": props,
        "summary": {
            "foundationExcerpt": synopsis[0] if synopsis else "",
            "storyPremise": " ".join(synopsis),
            "arcSummary": " ".join(
                str(item.get("statement") or "").strip()
                for item in themes
                if str(item.get("statement") or "").strip()
            ),
            "thematicThroughLines": [
                str(item.get("name") or item.get("statement") or "").strip()
                for item in themes
                if str(item.get("name") or item.get("statement") or "").strip()
            ],
            "sceneCount": len(scenes),
            "sceneTitles": [str(item.get("title") or item.get("id") or "") for item in scenes],
            "entityCounts": {
                "cast": int(values.get("outline.counts.cast") or len(cast)),
                "locations": int(values.get("outline.counts.locations") or len(locations)),
                "props": int(values.get("outline.counts.props") or len(props)),
            },
        },
        "narratives": [
            {
                "id": str(item.get("id") or ""),
                "title": item.get("title") or item.get("id") or "",
                "description": item.get("spine") or item.get("resolution") or "",
                "eventIds": [],
                "sceneIds": [],
                "castIds": [],
                "locationIds": [],
                "propIds": [],
                "entityIds": [],
            }
            for item in _socket_rows(outline_surface, "outline.narratives")
        ],
        "warnings": [],
        "artifactPaths": {},
    }


def _socket_skeleton_plan(
    project_dir: Path,
    outline_surface: dict[str, Any],
    entity_surface: dict[str, Any],
    script_surface: dict[str, Any],
) -> dict[str, Any]:
    scenes = _socket_rows(script_surface, "script.scenes")
    beats = _socket_rows(script_surface, "script.beats")
    moments = {
        str(item.get("id") or ""): item
        for item in _socket_rows(script_surface, "script.moments")
    }
    events = {
        str(item.get("id") or ""): item
        for item in _socket_rows(script_surface, "script.events")
    }
    dialogue = {
        str(item.get("id") or ""): item
        for item in _socket_rows(script_surface, "script.dialogue")
    }
    beats_by_scene: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for beat in beats:
        beats_by_scene[str(beat.get("scene_id") or "")].append(beat)
    for rows in beats_by_scene.values():
        rows.sort(
            key=lambda item: (
                item.get("delivery_order") is None and item.get("ordinal") is None,
                item.get("delivery_order") or item.get("ordinal") or item.get("number") or 0,
                str(item.get("id") or ""),
            )
        )

    bible = _socket_outline_bible(outline_surface, entity_surface, script_surface)
    location_names = _location_name_map_from_bible(bible)
    items: list[dict[str, Any]] = []
    for scene in sorted(
        scenes,
        key=lambda item: (
            item.get("number") is None,
            item.get("number") or 0,
            str(item.get("id") or ""),
        ),
    ):
        scene_id = str(scene.get("id") or "")
        scene_beats = beats_by_scene.get(scene_id, [])
        frames: list[dict[str, Any]] = []
        location_ids: list[str] = []
        cast_ids: list[str] = []
        prop_ids: list[str] = []
        scene_dialogue: list[dict[str, Any]] = []
        for beat in scene_beats:
            beat_events = [events.get(str(event_id), {}) for event_id in beat.get("events") or []]
            for event in beat_events:
                location_id = str(event.get("location") or "").strip()
                if location_id:
                    location_ids.append(location_id)
                prop_state = str(event.get("prop_state") or "").strip()
                if prop_state.startswith("prop_"):
                    prop_ids.append(prop_state.split()[0])
            beat_cast = [str(item) for item in beat.get("cast_present") or [] if str(item).strip()]
            cast_ids.extend(beat_cast)
            lines: list[dict[str, Any]] = []
            for dialogue_id in beat.get("dialogue") or []:
                record = dialogue.get(str(dialogue_id)) or {}
                text = str(record.get("text") or record.get("line") or "").strip()
                if not text:
                    continue
                line = {
                    "dialogueId": str(record.get("id") or dialogue_id),
                    "speaker": str(record.get("speaker") or "Dialogue"),
                    "text": text,
                    "line": text,
                    "performanceDirection": str(
                        record.get("delivery") or record.get("performance") or ""
                    ).strip(),
                }
                lines.append(line)
                scene_dialogue.append(line)
            action = str(
                beat.get("intent")
                or beat.get("initial_action")
                or beat.get("resolving_action")
                or beat.get("title")
                or ""
            ).strip()
            ordinal = _safe_int(
                beat.get("delivery_order") or beat.get("ordinal") or beat.get("number"),
                len(frames) + 1,
            )
            frames.append(
                {
                    "localFrame": ordinal,
                    "frameId": str(beat.get("id") or ""),
                    "beatId": str(beat.get("id") or ""),
                    "beatOrdinal": ordinal,
                    "isBeat": True,
                    "candidateFrameIds": [],
                    "frameCount": 0,
                    "description": action,
                    "actionSummary": action,
                    "narrativeBeat": action,
                    "camera": "",
                    "shotTypeTag": "",
                    "shotDescription": "",
                    "locationId": location_ids[-1] if location_ids else "",
                    "cast": beat_cast,
                    "castVariants": {},
                    "props": list(dict.fromkeys(prop_ids)),
                    "hasDialogue": bool(lines),
                    "dialogue": lines[0]["text"] if lines else "",
                    "dialogueLines": lines,
                    "blocking": "",
                    "source": "storyatom_socket",
                }
            )

        # SCRIPT REVIEW can open before beats finish compiling. Prefer authored
        # moments so ShotListView has cards instead of "Script structure is
        # being prepared" while script_generation is still writing beats.
        if not frames:
            moment_ids = [
                str(moment_id).strip()
                for moment_id in (scene.get("events") or [])
                if str(moment_id or "").strip()
            ]
            for index, moment_id in enumerate(moment_ids, start=1):
                moment = moments.get(moment_id) or {}
                line = str(moment.get("line") or moment.get("text") or "").strip()
                if not line:
                    continue
                participants = [
                    str(item).strip()
                    for item in (moment.get("participants") or moment.get("cast") or [])
                    if str(item or "").strip()
                ]
                cast_ids.extend(participants)
                frames.append(
                    {
                        "localFrame": index,
                        "frameId": moment_id,
                        "beatId": moment_id,
                        "beatOrdinal": index,
                        "isBeat": True,
                        "candidateFrameIds": [],
                        "frameCount": 0,
                        "description": line,
                        "actionSummary": line,
                        "narrativeBeat": line,
                        "camera": "",
                        "shotTypeTag": "",
                        "shotDescription": "",
                        "locationId": "",
                        "cast": participants,
                        "castVariants": {},
                        "props": [],
                        "hasDialogue": False,
                        "dialogue": "",
                        "dialogueLines": [],
                        "blocking": "",
                        "source": "storyatom_moment_fallback",
                    }
                )
            if not frames:
                synopsis = str(scene.get("title") or scene.get("summary") or scene_id).strip()
                if synopsis:
                    frames.append(
                        {
                            "localFrame": 1,
                            "frameId": scene_id,
                            "beatId": scene_id,
                            "beatOrdinal": 1,
                            "isBeat": True,
                            "candidateFrameIds": [],
                            "frameCount": 0,
                            "description": synopsis,
                            "actionSummary": synopsis,
                            "narrativeBeat": synopsis,
                            "camera": "",
                            "shotTypeTag": "",
                            "shotDescription": "",
                            "locationId": "",
                            "cast": [],
                            "castVariants": {},
                            "props": [],
                            "hasDialogue": False,
                            "dialogue": "",
                            "dialogueLines": [],
                            "blocking": "",
                            "source": "storyatom_scene_fallback",
                        }
                    )

        moment_lines = [
            str((moments.get(str(moment_id)) or {}).get("line") or "").strip()
            for moment_id in scene.get("events") or []
        ]
        moment_lines = [line for line in moment_lines if line]
        start = moment_lines[0] if moment_lines else (frames[0].get("description") if frames else "")
        end = moment_lines[-1] if moment_lines else (frames[-1].get("actionSummary") if frames else "")
        location_ids = list(dict.fromkeys(location_ids))
        cast_ids = list(dict.fromkeys(cast_ids))
        prop_ids = list(dict.fromkeys(prop_ids))
        flow = _outline_scene_projection(
            frames,
            start=start,
            end=end,
            entity_ids=[*cast_ids, *prop_ids, *location_ids],
        )
        if moment_lines:
            flow["events"] = moment_lines[:5]
        deduped_dialogue = dedupe_dialogue_records(scene_dialogue)
        location_id = location_ids[0] if location_ids else ""
        title = str(scene.get("title") or scene_id)
        synopsis = " ".join(moment_lines) or str(start or "")
        items.append(
            {
                "id": scene_id,
                "beatId": scene_id,
                "sceneId": scene_id,
                "number": _safe_int(scene.get("number"), len(items) + 1),
                "heading": title,
                "title": title,
                "summary": synopsis,
                "description": synopsis,
                "synopsis": synopsis,
                "location": location_names.get(location_id, location_id),
                "locationId": location_id,
                "characters": cast_ids,
                "propsPresent": prop_ids,
                "estimatedFrames": 0,
                "timeOfDay": None,
                "intExt": "",
                "entryConditions": start or None,
                "exitConditions": end or None,
                "continuityNotes": None,
                "scenePack": None,
                "frames": frames,
                "dialogueLines": deduped_dialogue,
                **flow,
            }
        )

    markdown = _atom_outline_markdown(project_dir)
    return {
        "scenes": items,
        "totalScenes": len(items),
        "estimatedDuration": max(0, len(items) * 8),
        "markdown": markdown,
        "outlineSections": _attach_comic_panel_beats(
            _build_outline_sections(markdown, items, bible, {}),
            project_dir,
        ),
        "summary": bible.get("summary") or {},
        "bible": bible,
        "scenePacks": [],
        "source": "storyatom_sockets",
        "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES),
    }


def _build_skeleton_plan(
    project_dir: Path,
    *,
    outline_surface: dict[str, Any] | None = None,
    entity_surface: dict[str, Any] | None = None,
    script_surface: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Studio outline plan from atom_outline (Story Atom stages 1–4).

    Graph-v5 scenes produced by atom_outline / stage1 are authoritative.
    """
    if all(
        (surface or {}).get("ready")
        for surface in (outline_surface, entity_surface, script_surface)
    ):
        return _socket_skeleton_plan(
            project_dir,
            outline_surface or {},
            entity_surface or {},
            script_surface or {},
        )

    graph = _graph_data(project_dir)

    # Direct v0.2.1 / Story Atom projects: scene cards come from graph-v5 SCENES
    # (title, ordinal, start/end, entity ids) with beats folded in as the
    # scene flow — v5 beats are sub-scene units, never cards of their own.
    graph_v5 = graph.get("graph_v5") if isinstance(graph.get("graph_v5"), dict) else {}
    if not graph_v5 and int(graph.get("schema_version") or 0) == 5:
        graph_v5 = graph
    from web.workspace_graph_v5 import direct_outline_scenes, direct_script_scenes

    direct_items = direct_outline_scenes(graph_v5)
    script_items = direct_script_scenes(graph_v5)
    if direct_items:
        outline_markdown = _atom_outline_markdown(project_dir)
        bible = _build_outline_bible(project_dir)
        return {
            "scenes": direct_items,
            "totalScenes": len(direct_items),
            "estimatedDuration": max(0, len(direct_items) * 8),
            "markdown": outline_markdown,
            "outlineSections": _attach_comic_panel_beats(
                _build_outline_sections(outline_markdown, direct_items, bible, graph),
                project_dir,
            ),
            "outlineProjection": {"scenes": direct_items},
            "scriptProjection": {"scenes": script_items},
            "summary": bible.get("summary") or {},
            "bible": bible,
            "scenePacks": [],
            "source": "atom_outline",
            "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES),
        }

    beats = graph.get("beats") if isinstance(graph.get("beats"), dict) else {}
    beat_order = graph.get("beat_order") if isinstance(graph.get("beat_order"), list) else []
    legacy_scenes = graph.get("scenes") or {}
    legacy_scene_order = graph.get("scene_order") or sorted(legacy_scenes.keys())
    locations = _graph_registry(graph, "locations")
    skeleton_markdown = _atom_outline_markdown(project_dir)
    bible = _build_outline_bible(project_dir)
    scene_packs = _build_outline_scene_packs(project_dir)
    scene_pack_by_id = {str(pack.get("beatId") or pack.get("sceneId") or ""): pack for pack in scene_packs}
    outline_frames_by_scene = _parse_outline_frames(skeleton_markdown)
    graph_frames_by_beat = _graph_outline_frames_by_beat(graph)
    if graph_frames_by_beat:
        outline_frames_by_scene = graph_frames_by_beat

    if not beats and not legacy_scenes:
        # Manifest-era project: the outline lives in creative_output/manifest.md
        # and there is no graph artifact yet. Read it rather than returning an
        # empty card list, which showed as a blank Outline tab with no error.
        (
            manifest_beats,
            manifest_beat_order,
            manifest_locations,
            manifest_frames,
        ) = _manifest_outline_sources(skeleton_markdown)
        if manifest_beats:
            beats = manifest_beats
            beat_order = manifest_beat_order
            locations = {**manifest_locations, **locations}
            outline_frames_by_scene = {**outline_frames_by_scene, **manifest_frames}
            LOGGER.info(
                "outline_manifest_fallback beats=%d frames=%d",
                len(manifest_beats),
                sum(len(rows) for rows in manifest_frames.values()),
            )

    items: list[dict[str, Any]] = []
    if beats:
        ordered_beat_ids = [str(item) for item in beat_order if str(item) in beats] or list(beats.keys())
        for beat_id in ordered_beat_ids:
            beat = beats.get(beat_id) if isinstance(beats.get(beat_id), dict) else {}
            location_id = str(beat.get("primary_location") or "").strip()
            location_node = locations.get(location_id, {})
            location_name = location_node.get("name") or location_id or ""
            frames_for_beat = outline_frames_by_scene.get(str(beat_id), [])
            flow = _outline_scene_projection(
                frames_for_beat,
                start=beat.get("scene_start") or beat.get("initial_action") or beat.get("entry_conditions"),
                end=beat.get("scene_end") or beat.get("resolving_action") or beat.get("exit_conditions"),
                entity_ids=[*(beat.get("cast_present") or []), *(beat.get("props_present") or []), location_id],
            )
            items.append(
                {
                    "id": beat_id,
                    "beatId": beat_id,
                    "sceneId": beat_id,
                    "number": len(items) + 1,
                    "heading": beat.get("title") or beat_id,
                    "title": beat.get("title") or "",
                    "description": " ".join(
                        part
                        for part in [
                            str(beat.get("time_of_day") or "").strip(),
                            f"Location: {location_name}" if location_name else "",
                        ]
                        if part
                    ),
                    "location": location_name,
                    "locationId": location_id,
                    "characters": list(beat.get("cast_present") or []),
                    "propsPresent": list(beat.get("props_present") or []),
                    "estimatedFrames": len(frames_for_beat) or len(beat.get("frame_ids") or []),
                    "timeOfDay": beat.get("time_of_day") or None,
                    "intExt": "",
                    "entryConditions": None,
                    "exitConditions": None,
                    "continuityNotes": None,
                    "scenePack": scene_pack_by_id.get(str(beat_id)),
                    "frames": frames_for_beat,
                    **flow,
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
            frames_for_scene = outline_frames_by_scene.get(str(scene_id), [])
            flow = _outline_scene_projection(
                frames_for_scene,
                start=scene.get("entry_conditions") or pack_contract.get("entry_conditions"),
                end=scene.get("exit_conditions") or pack_contract.get("exit_conditions"),
                entity_ids=[*(scene.get("cast_present") or []), *(scene.get("props_present") or []), str(location_id or "")],
            )
            items.append(
                {
                    "id": scene_id,
                    "beatId": beat_id,
                    "sceneId": beat_id,
                    "number": scene.get("scene_number") or len(items) + 1,
                    "heading": scene.get("scene_heading") or scene.get("title") or scene_id,
                    "title": scene.get("title") or "",
                    "description": pack_summary or scene.get("emotional_arc") or scene.get("entry_conditions") or scene.get("title") or "",
                    "location": location_name,
                    "locationId": location_id or "",
                    "characters": list(scene.get("cast_present") or []),
                    "propsPresent": list(scene.get("props_present") or []),
                    "estimatedFrames": _safe_int(scene.get("frame_count"), _safe_int(pack_contract.get("frame_budget"), len(scene.get("frame_ids") or []))),
                    "timeOfDay": scene.get("time_of_day") or None,
                    "intExt": scene.get("int_ext") or "",
                    "entryConditions": scene.get("entry_conditions") or None,
                    "exitConditions": scene.get("exit_conditions") or None,
                    "continuityNotes": scene.get("continuity_notes") or None,
                    "scenePack": scene_pack,
                    "frames": frames_for_scene,
                    **flow,
                }
            )

    # Fallback: Phase 1 review happens before graphing; Scene Packs are the
    # authoritative structured outline in that window.
    if not items:
        items = _scene_items_from_scene_packs(scene_packs, bible) or _parse_scene_drafts(project_dir)
        for item in items:
            if not item.get("frames"):
                item["frames"] = outline_frames_by_scene.get(str(item.get("id") or ""), [])

    return {
        "scenes": items,
        "totalScenes": len(items),
        "estimatedDuration": max(0, len(items) * 8),
        "markdown": skeleton_markdown,
        "outlineSections": _attach_comic_panel_beats(
            _build_outline_sections(skeleton_markdown, items, bible, graph),
            project_dir,
        ),
        "summary": bible.get("summary") or {},
        "bible": bible,
        "scenePacks": scene_packs,
    }
