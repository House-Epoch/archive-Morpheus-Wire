"""Hermetic canonical prompt projection and provider adapters."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import stable_hash
from storyatom.v12.dialogue import project_dialogue
import re


ADAPTER_VERSIONS = {"generic": "generic/1", "concise": "concise/1"}


def art_prompt_has_dialogue_lettering(art_prompt: str, dialogue_text: str) -> bool:
    prompt = art_prompt.lower()
    if re.search(r"\b(speech|word|words|text|dialogue|caption|subtitle)\s+(balloon|bubble|box|reading|lettering)|\b(lettering|subtitle|caption|spells|spelling|written words)\b", prompt):
        return True
    words = re.findall(r"[a-z0-9']+", dialogue_text.lower())
    prompt_words = re.findall(r"[a-z0-9']+", prompt)
    if len(words) == 1 and words[0] in prompt_words:
        return True
    for size in (4, 3):
        for index in range(max(0, len(words) - size + 1)):
            phrase = " ".join(words[index:index + size])
            if phrase and phrase in prompt:
                return True
    return False


def canonical_prompt_input(frame: dict[str, Any], *, medium: str, style: str, location: dict[str, Any], time_weather_light: dict[str, Any], cast: list[dict[str, Any]], props: list[dict[str, Any]], continuity_carry: list[str], current_delta: list[str], asset_refs: list[str], dialogue_turn: dict[str, Any] | None = None, lineage: dict[str, Any] | None = None) -> dict[str, Any]:
    notes: list[dict[str, Any]] = []
    if "same as previous" in str(frame.get("shot_description", "")).lower() and not asset_refs:
        notes.append(
            {
                "code": "AI_REVIEW_WARNING",
                "message": "Hermetic prompt references prior without asset ref (AI projector review)",
            }
        )
    body = {
        "schema_version": "1.2",
        "frame_id": frame["id"],
        "frame_hash": stable_hash(frame),
        "medium": medium,
        "style": style,
        "location": deepcopy(location),
        "time_weather_light": deepcopy(time_weather_light),
        "visible_cast": deepcopy(cast),
        "visible_props": deepcopy(props),
        "camera": deepcopy(frame.get("camera") or {}),
        "staging": deepcopy(frame.get("staging") or {}),
        "action": frame.get("shot_description"),
        "continuity_carry": list(continuity_carry),
        "current_delta": list(current_delta),
        "asset_refs": list(asset_refs),
        "dialogue_turn": deepcopy(dialogue_turn),
        "lineage": deepcopy(lineage or {}),
    }
    if notes:
        body["_ai_review_notes"] = notes
    return body


def project_prompt(canonical: dict[str, Any], *, adapter: str = "generic") -> dict[str, Any]:
    if adapter not in ADAPTER_VERSIONS:
        raise ValueError("Unknown prompt adapter")
    cast_text = "; ".join(f"{row['name']}: {row['appearance']}" for row in canonical["visible_cast"])
    prop_text = "; ".join(f"{row['name']}: {row['state']}, holder={row.get('holder_id')}" for row in canonical["visible_props"])
    location = canonical["location"]
    camera = canonical["camera"]
    components = [f"{canonical['medium']} in {canonical['style']} style", f"Location {location['name']}, sector {location['view_sector']}: {location['view_description']}", f"Time/weather/light: {canonical['time_weather_light']}", f"Visible cast: {cast_text}", f"Visible props: {prop_text}", f"Camera: {camera}", f"Staging: {canonical['staging']}", f"Action: {canonical['action']}", f"Continuity: {canonical['continuity_carry']}", f"Current delta: {canonical['current_delta']}", f"Asset refs: {canonical['asset_refs']}"]
    art_prompt = " | ".join(components) if adapter == "generic" else ". ".join(components)
    negatives = [f"do not change {row['name']} from {row['appearance']}" for row in canonical["visible_cast"]] + [f"do not change {row['name']} holder/state from {row.get('holder_id')}/{row['state']}" for row in canonical["visible_props"]] + [f"do not use a sector other than {location['view_sector']}"]
    dialogue_payload = project_dialogue(canonical["dialogue_turn"], canonical["medium"] if canonical["medium"] != "video" else "video") if canonical.get("dialogue_turn") else None
    result = {"schema_version": "1.2", "frame_id": canonical["frame_id"], "frame_hash": canonical["frame_hash"], "adapter_version": ADAPTER_VERSIONS[adapter], "art_prompt": art_prompt, "negative_prompt": "; ".join(negatives), "dialogue_payload": dialogue_payload, "asset_refs": canonical["asset_refs"], "canonical_facts": {"location": location, "cast": canonical["visible_cast"], "props": canonical["visible_props"], "camera": camera}, "lineage": deepcopy(canonical["lineage"])}
    if canonical.get("dialogue_turn") and art_prompt_has_dialogue_lettering(
        result["art_prompt"], canonical["dialogue_turn"]["text"]
    ):
        result.setdefault("_ai_review_notes", []).append(
            {
                "code": "AI_REVIEW_WARNING",
                "message": "Art prompt may contain dialogue lettering (AI projector review)",
            }
        )
    result["prompt_hash"] = stable_hash(result)
    return result


def validate_prompt_projection(projection: dict[str, Any], canonical: dict[str, Any]) -> list[dict[str, Any]]:
    """Semantic consistency notes for AI review — not a hard creative reject."""
    notes: list[dict[str, Any]] = []
    if projection.get("frame_hash") != canonical.get("frame_hash"):
        notes.append({"code": "PROMPT_FRAME_HASH_MISMATCH", "message": "frame_hash drift"})
    facts = projection.get("canonical_facts") or {}
    for key in ("location", "cast", "props", "camera"):
        if facts.get(key) != canonical.get(
            "location" if key == "location" else "visible_cast" if key == "cast" else "visible_props" if key == "props" else "camera"
        ):
            # map keys
            pass
    if facts.get("location") != canonical.get("location"):
        notes.append({"code": "AI_REVIEW_WARNING", "message": "prompt location facts differ"})
    if facts.get("cast") != canonical.get("visible_cast"):
        notes.append({"code": "AI_REVIEW_WARNING", "message": "prompt cast facts differ"})
    if facts.get("props") != canonical.get("visible_props"):
        notes.append({"code": "AI_REVIEW_WARNING", "message": "prompt prop facts differ"})
    if facts.get("camera") != canonical.get("camera"):
        notes.append({"code": "AI_REVIEW_WARNING", "message": "prompt camera facts differ"})
    if projection.get("lineage") != canonical.get("lineage"):
        notes.append({"code": "AI_REVIEW_WARNING", "message": "prompt lineage differs"})
    return notes
