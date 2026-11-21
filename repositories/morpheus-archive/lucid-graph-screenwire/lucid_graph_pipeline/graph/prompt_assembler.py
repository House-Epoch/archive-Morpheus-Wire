"""
Prompt Assembler — Deterministic graph → prompt construction
=============================================================

Builds Chinese bilingual image prompts and video motion prompts
directly from graph data. No LLM involved.

Image prompts follow the 6-segment Chinese bilingual template from
the Production Coordinator spec. Video prompts follow the Video Agent
layered structure. Both are assembled from structured graph fields.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Optional

from .schema import (
    NarrativeGraph, FrameNode, CastFrameState, CastNode,
    LocationNode, SceneNode, DialogueNode, PropFrameState,
    LocationFrameState, FormulaTag, LightingDirection, LightingQuality,
    Posture, EmotionalArc, FrameComposition, FrameEnvironment,
)
from .api import get_frame_context


# ═══════════════════════════════════════════════════════════════════════════════
# LOOKUP TABLES
# ═══════════════════════════════════════════════════════════════════════════════

# Media type → style prefix (from Scene Coordinator spec)
MEDIA_STYLE_PREFIX = {
    "live_action": "Photorealistic cinematic still, professional lighting, shallow depth of field, ",
    "anime": "High-quality anime illustration, clean linework, vibrant colors, studio-quality anime art style, ",
    "cinematic": "Cinematic film still, photorealistic, dramatic lighting, ",
    "2d_cartoon": "Professional 2D animation style, clean cel-shaded, expressive character design, ",
    "3d_animation": "High-quality 3D animated render, Pixar-quality, clean geometry, professional lighting, ",
    "realistic_3d": "Photorealistic 3D render, raytraced lighting, physically-based materials, cinematic, ",
    "noir": "Film noir style, high contrast black and white, dramatic shadows, ",
    "painterly": "Oil painting style, painterly rendering, expressive brushwork, ",
    "comic": "Comic book art style, bold ink lines, flat colors, ",
}

# Formula tag → lens spec + shot description
FORMULA_LENS = {
    "F01": ("75mm T2.0", "Character portrait, emotional lighting"),
    "F02": ("50mm T2.8", "Two-shot, relationship staging"),
    "F03": ("35mm T4.0", "Wide group framing"),
    "F04": ("85mm T1.8", "Tight MCU, shallow DOF"),
    "F05": ("65mm T2.5", "Over-shoulder dialogue"),
    "F06": ("40mm T3.2", "Wide dialogue with environment"),
    "F07": ("24mm T5.6", "Deep focus wide establishing shot"),
    "F08": ("100mm macro T2.8", "Detail shot, tight on texture"),
    "F09": ("35mm T3.2", "Movement through space, doorway framing"),
    "F10": ("28mm T2.8", "Dynamic action, motion energy"),
    "F11": ("50mm T2.0", "Character-object interaction"),
    "F12": ("40mm T4.0", "Time passage, symbolic"),
    "F13": ("85mm T1.4", "Dreamlike, soft edges"),
    "F14": ("35mm T2.8", "Beat-synced visual"),
    "F15": ("50mm T2.0", "Lyric visualization"),
    "F16": ("35mm T2.8", "Performance shot"),
    "F17": ("35mm T2.8", "Liminal transition"),
    "F18": ("50mm T2.0", "Dramatic emphasis"),
}

# Formula tag → (shot, angle, lens, movement) for frame composition construction.
# Promoted from test006/test007 process_all.py LENS_MAP. Used by normalize_graph
# to fill missing FrameComposition fields from formula_tag.
FORMULA_LENS_MAP: dict[str, tuple[str, str, str, str]] = {
    "F01": ("medium_close_up", "eye_level", "75mm T2.0", "static"),
    "F02": ("medium_two_shot", "eye_level", "50mm T2.8", "static"),
    "F03": ("wide_group", "eye_level", "35mm T2.8", "slow_pan"),
    "F04": ("close_up", "eye_level", "85mm T1.8", "subtle_drift"),
    "F05": ("over_shoulder", "eye_level", "65mm T2.5", "static"),
    "F06": ("wide_dialogue", "eye_level", "35mm T2.8", "static"),
    "F07": ("wide", "eye_level", "24mm T5.6", "slow_pan"),
    "F08": ("insert", "varies", "100mm T2.8", "static"),
    "F09": ("wide", "eye_level", "35mm T4", "tracking"),
    "F10": ("medium_action", "eye_level", "50mm T2.8", "tracking"),
    "F11": ("close_up_detail", "slight_high", "50mm T2.0", "push_into_detail"),
    "F12": ("wide", "eye_level", "35mm T4", "slow_pan"),
    "F13": ("close_up", "eye_level", "50mm T2.0", "gentle_drift"),
    "F17": ("wide", "eye_level", "35mm T4", "static"),
    "F18": ("medium_close_up", "low", "50mm T2.0", "slow_push"),
}

# Video formula tag → shot type + camera defaults
FORMULA_VIDEO = {
    "F01": ("Medium close-up", "Static or very slow push", "Character expression, subtle body language"),
    "F02": ("Medium two-shot", "Static", "Character-to-character dynamics"),
    "F03": ("Wide group shot", "Slow pan or static", "Group movement"),
    "F04": ("Close-up", "Static, subtle drift", "Speaking emotional delivery"),
    "F05": ("Over-shoulder", "Static", "Speaker + listener reaction"),
    "F06": ("Medium wide", "Static or gentle tracking", "Both characters + environment"),
    "F07": ("Wide establishing", "Slow pan or gentle crane", "Environmental motion, atmosphere"),
    "F08": ("Extreme close-up", "Static or very slow push", "Texture, light, detail"),
    "F09": ("Medium", "Tracking or dolly", "Movement through space"),
    "F10": ("Medium or wide", "Tracking alongside", "Full body locomotion"),
    "F11": ("Medium close-up", "Static, push into detail", "Hands + object"),
    "F12": ("Variable", "Time-lapse suggestion", "Light shift, symbolic change"),
    "F13": ("Close-up or medium", "Gentle drift, soft focus", "Dreamlike, slow subtle movement"),
    "F17": ("Medium", "Slow, liminal", "Bridge motion"),
    "F18": ("Dramatic angle", "Slow push or crane", "Dramatic weight"),
}

# Time of day → Chinese descriptor
TIME_CHINESE = {
    "dawn": "破晓微光",
    "morning": "清晨",
    "midday": "正午阳光",
    "afternoon": "午后斜阳",
    "dusk": "黄昏暮色",
    "night": "夜色深沉",
}

# Lighting direction → Chinese
LIGHTING_DIR_CHINESE = {
    "top": "从头顶",
    "side_left": "从左侧",
    "side_right": "从右侧",
    "side_raking": "以低角度侧面",
    "back": "从身后",
    "rim": "勾勒轮廓",
    "under": "从下方",
    "ambient": "环境光均匀",
    "split": "分割式",
}

# Lighting quality → Chinese
LIGHTING_QUAL_CHINESE = {
    "harsh": "强烈的",
    "soft": "柔和的",
    "diffused": "散射的",
    "dappled": "斑驳的",
    "volumetric": "体积感的",
    "flickering": "摇曳的",
}

# Posture → Chinese
POSTURE_CHINESE = {
    "standing": "站立",
    "sitting": "端坐",
    "crouching": "蹲伏",
    "kneeling": "跪着",
    "lying": "躺卧",
    "walking": "行走",
    "running": "奔跑",
    "leaning": "倚靠",
    "hunched": "弓身",
}

# Material → anti-CG imperfection anchor
MATERIAL_IMPERFECTION = {
    "wood": "木纹裂缝",
    "metal": "金属氧化痕迹",
    "stone": "石面风化纹理",
    "silk": "织物褶皱与磨损",
    "leather": "皮革使用痕迹",
    "bamboo": "竹节纹理与裂痕",
    "ceramic": "釉面细裂纹",
    "paper": "纸张泛黄褶皱",
    "cloth": "织物褶皱与磨损",
    "skin": "皮肤毛孔与细纹",
    "lattice": "木纹裂缝",
    "lacquer": "漆面微裂",
}

# Film stock by mood
FILM_STOCK = {
    "warm": "Kodak 5219 500T",
    "cool": "Fujifilm Eterna 500T",
    "neutral": "Kodak 5207 250D",
    "dramatic": "Kodak 5219 500T pushed +1",
    "soft": "Fujifilm Eterna Vivid 160T",
}


STATE_TAG_ALIASES = {
    "default": "base",
    "normal": "base",
    "standard": "base",
}
STATE_TOKEN_STOPWORDS = {
    "and", "the", "with", "same", "character", "keep", "look", "looks",
    "wearing", "wear", "worn", "change", "changed", "current", "appearance",
    "outfit", "clothes", "clothing", "state", "style", "from", "into", "over",
    "under", "for", "this", "that", "their", "there", "have", "has",
}


def _get_field(obj: object, field: str, default=None):
    if isinstance(obj, dict):
        return obj.get(field, default)
    return getattr(obj, field, default)


def _normalize_style_prefix(prefix: str) -> str:
    cleaned = _normalize_ws(prefix)
    if not cleaned:
        return ""
    if cleaned[-1] not in ",.;:!?":
        cleaned += "."
    return cleaned + " "


def _clean_prompt_fragment(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return ", ".join(
            cleaned for cleaned in (_clean_prompt_fragment(v) for v in value)
            if cleaned
        )

    text = _normalize_ws(str(value))
    if not text:
        return ""

    text = re.sub(
        r"\b(?:cast|scene|loc|prop|frame)_(?:\d+_)?([a-z0-9_]+)\b",
        lambda m: m.group(1).replace("_", " "),
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"(?<=\w)_(?=\w)", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" ,.;")


def normalize_state_tag_key(tag: str | None) -> str:
    cleaned = _clean_prompt_fragment(tag).lower().replace(" ", "_")
    cleaned = re.sub(r"[^a-z0-9_]+", "", cleaned)
    if not cleaned:
        return "base"
    return STATE_TAG_ALIASES.get(cleaned, cleaned)


def _state_signal_tokens(values: list[str]) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        cleaned = _clean_prompt_fragment(value).lower()
        for token in re.findall(r"[a-z0-9]+", cleaned):
            if len(token) <= 2 or token in STATE_TOKEN_STOPWORDS:
                continue
            tokens.add(token)
    return tokens


def get_cast_state_variants(cast: CastNode | dict | None) -> dict[str, object]:
    variants = _get_field(cast, "state_variants", {}) or {}
    normalized: dict[str, object] = {}
    for key, variant in variants.items():
        variant_tag = normalize_state_tag_key(
            _get_field(variant, "state_tag") or key
        )
        if variant_tag != "base":
            normalized[variant_tag] = variant
    return normalized


def infer_active_state_tag(cast: CastNode | dict | None, cast_state: CastFrameState | dict | None) -> str:
    variants = get_cast_state_variants(cast)
    if not variants:
        return "base"

    current_tag = normalize_state_tag_key(_get_field(cast_state, "active_state_tag", "base"))

    signals = [
        *(_get_field(cast_state, "clothing_current", []) or []),
        _get_field(cast_state, "hair_state", ""),
        _get_field(cast_state, "injury", ""),
        _get_field(cast_state, "clothing_state", ""),
    ]
    signal_tokens = _state_signal_tokens(signals)
    if not signal_tokens:
        return current_tag if current_tag in variants else "base"

    best_tag = "base"
    best_score = 0
    second_best = 0
    current_score = 0

    for tag, variant in variants.items():
        variant_signals = [
            tag,
            _get_field(variant, "state_tag", ""),
            _get_field(variant, "description", ""),
        ]
        variant_tokens = _state_signal_tokens(variant_signals)
        overlap = signal_tokens & variant_tokens
        if not overlap:
            score = 0
        else:
            score = len(overlap) * 2
            variant_desc = _clean_prompt_fragment(_get_field(variant, "description", "")).lower()
            for signal in signals:
                cleaned_signal = _clean_prompt_fragment(signal).lower()
                if cleaned_signal and cleaned_signal in variant_desc:
                    score += 2

        if score > best_score:
            second_best = best_score
            best_score = score
            best_tag = tag
        elif score > second_best:
            second_best = score
        if tag == current_tag:
            current_score = score

    if current_tag not in {"base", *variants.keys()}:
        return best_tag if best_score >= 4 and best_score > second_best else "base"
    if current_tag in variants and best_tag != current_tag:
        if best_score >= 6 and best_score >= current_score + 3 and best_score > second_best:
            return best_tag
        return current_tag
    if current_tag == "base" and best_score >= 6 and best_score > second_best:
        return best_tag
    return current_tag if current_tag in variants else "base"


def resolve_cast_variant_image_path(cast: CastNode | dict | None, cast_state: CastFrameState | dict | None) -> str | None:
    active_tag = infer_active_state_tag(cast, cast_state)
    if active_tag == "base":
        return None
    variant = get_cast_state_variants(cast).get(active_tag)
    return _get_field(variant, "image_path")


def _existing_project_path(base: Path, candidate: str | None) -> str | None:
    if not candidate:
        return None
    path = Path(candidate)
    abs_path = path if path.is_absolute() else base / path
    if not abs_path.exists():
        return None
    try:
        return str(abs_path.relative_to(base))
    except ValueError:
        return str(abs_path)


def _append_unique_ref(refs: list[str], candidate: str | None) -> None:
    if candidate and candidate not in refs:
        refs.append(candidate)


def _find_storyboard_ref(base: Path, frame_id: str) -> str | None:
    storyboard_dir = base / "frames" / "storyboards"
    if not storyboard_dir.exists():
        return None
    frame_match = re.search(r"f_(\d+)", frame_id)
    if not frame_match:
        return None
    frame_num = int(frame_match.group(1))
    for sb_file in storyboard_dir.glob("chain_*_storyboard.png"):
        match = re.match(r"chain_(\d+)_(f_\d+)_to_(f_\d+)_storyboard$", sb_file.stem)
        if not match:
            continue
        start_num = int(re.search(r"f_(\d+)", match.group(2)).group(1))
        end_num = int(re.search(r"f_(\d+)", match.group(3)).group(1))
        if start_num <= frame_num <= end_num:
            return _existing_project_path(base, str(sb_file))
    return None


# ═══════════════════════════════════════════════════════════════════════════════
# IMAGE PROMPT ASSEMBLY
# ═══════════════════════════════════════════════════════════════════════════════


def assemble_image_prompt(graph: NarrativeGraph, frame_id: str, project_dir: str | Path | None = None) -> dict:
    """Build a complete image composition prompt for a frame.

    Returns dict with:
        prompt: str — the full Chinese bilingual prompt
        ref_images: list[str] — reference image paths
        size: str — aspect ratio size param
        out_path: str — output file path
    """
    ctx = get_frame_context(graph, frame_id)
    frame = ctx["frame"]
    scene = ctx["scene"] or {}
    visual = ctx["visual"]
    world = ctx["world"]

    style_prefix = _normalize_style_prefix(visual.get("style_prefix") or MEDIA_STYLE_PREFIX.get(
        visual.get("media_type", "live_action"), MEDIA_STYLE_PREFIX["live_action"]
    ))

    # ── Segment 1: Scene description (场景描述)
    # Prefer frame-level time_of_day, fall back to scene
    frame_tod = frame.get("time_of_day") or scene.get("time_of_day", "")
    time_cn = TIME_CHINESE.get(frame_tod, "")
    location = ctx["location"] or {}
    loc_desc = _clean_prompt_fragment(location.get("description", ""))
    loc_atmosphere = _clean_prompt_fragment(location.get("atmosphere", ""))

    # Check for location state override
    loc_state = ctx.get("location_state")
    if loc_state:
        if loc_state.get("atmosphere_override"):
            loc_atmosphere = _clean_prompt_fragment(loc_state["atmosphere_override"])
        modifiers = loc_state.get("condition_modifiers", [])
        if modifiers:
            modifier_text = "，".join(_clean_prompt_fragment(modifier) for modifier in modifiers if modifier)
            if modifier_text:
                loc_atmosphere += ("，" if loc_atmosphere else "") + modifier_text
        if loc_state.get("lighting_override"):
            lighting_override = _clean_prompt_fragment(loc_state["lighting_override"])
            if lighting_override:
                loc_atmosphere += ("，" if loc_atmosphere else "") + lighting_override

    scene_desc = f"{time_cn}，{loc_desc}" if loc_desc else time_cn
    if loc_atmosphere:
        scene_desc += f"。{loc_atmosphere}"

    # ── Segment 2: Character action & emotion (人物动作与情绪)
    char_segments = []
    for cs in ctx.get("cast_states", []):
        if cs.get("frame_role") in ("referenced", None):
            continue
        name = _get_cast_name(ctx["cast"], cs["cast_id"])
        action = _clean_prompt_fragment(cs.get("action", ""))
        emotion = _clean_prompt_fragment(cs.get("emotion", ""))
        posture = cs.get("posture", "")
        posture_cn = POSTURE_CHINESE.get(posture, "")
        clothing_state = cs.get("clothing_state", "base")
        clothing_current = [_clean_prompt_fragment(item) for item in cs.get("clothing_current", []) if item]
        hair_state = _clean_prompt_fragment(cs.get("hair_state"))
        injury = _clean_prompt_fragment(cs.get("injury"))
        eye_direction = _clean_prompt_fragment(cs.get("eye_direction"))
        screen_position = cs.get("screen_position")
        looking_at = _clean_prompt_fragment(cs.get("looking_at"))

        parts = []
        if name:
            parts.append(name)
        # Screen position (where in frame)
        if screen_position:
            position_cn = {
                "frame_left": "画面左侧", "frame_right": "画面右侧",
                "frame_center": "画面中央",
                "frame_left_third": "画面左三分之一", "frame_right_third": "画面右三分之一",
            }.get(screen_position, screen_position)
            parts.append(f"位于{position_cn}")
        # Wardrobe override (only if changed from base)
        if clothing_state != "base" and clothing_current:
            parts.append(f"身穿{'，'.join(clothing_current)}")
        # Hair state override
        if hair_state:
            parts.append(f"，发型{hair_state}")
        # Injury
        if injury:
            parts.append(f"，{injury}")
        # Action/posture
        if action:
            parts.append(f"正在{action}")
        elif posture_cn:
            parts.append(posture_cn)
        # Emotion
        if emotion:
            parts.append(f"，表情{emotion}")
        # Looking at / gaze direction
        if looking_at:
            if looking_at == "camera":
                parts.append(f"，目光朝向镜头")
            elif looking_at == "distance":
                parts.append(f"，目光望向远方")
            else:
                # Resolve cast/prop name
                look_name = _get_cast_name(ctx["cast"], looking_at) or looking_at
                parts.append(f"，目光朝向{look_name}")
        # Eye direction (fallback if looking_at not set)
        elif eye_direction:
            parts.append(f"，目光{eye_direction}")

        if parts:
            char_segments.append("".join(parts))

    char_desc = "。".join(char_segments) if char_segments else ""

    # ── Segment 3: Environmental details (环境细节)
    env = frame.get("environment", {})
    env_parts = []
    fg = [_clean_prompt_fragment(item) for item in env.get("foreground_objects", []) if item]
    if fg:
        env_parts.append("前景：" + "，".join(fg[:3]))
    mid = _clean_prompt_fragment(env.get("midground_detail"))
    if mid:
        env_parts.append(f"中景：{mid}")
    bg = _clean_prompt_fragment(env.get("background_depth"))
    if bg:
        env_parts.append(f"远景：{bg}")
    atmo = env.get("atmosphere", {})
    particles = _clean_prompt_fragment(atmo.get("particles"))
    if particles:
        env_parts.append(f"空气中{particles}在光线中漂浮")
    ambient = _clean_prompt_fragment(atmo.get("ambient_motion"))
    if ambient:
        env_parts.append(ambient)

    # Background enrichment from FrameBackground
    bg_data = frame.get("background", {})
    if bg_data.get("visible_description"):
        env_parts.append(f"背景：{_clean_prompt_fragment(bg_data['visible_description'])}")
    if bg_data.get("depth_layers"):
        for layer in bg_data["depth_layers"][:2]:
            cleaned_layer = _clean_prompt_fragment(layer)
            if cleaned_layer:
                env_parts.append(cleaned_layer)

    env_desc = "。".join(env_parts) if env_parts else ""

    # ── Segment 4: Lighting (光影描述)
    lighting = env.get("lighting", {})
    light_parts = []
    source = _clean_prompt_fragment(lighting.get("motivated_source", ""))
    quality = LIGHTING_QUAL_CHINESE.get(lighting.get("quality", ""), "")
    color = _clean_prompt_fragment(lighting.get("color_temp", ""))
    direction = LIGHTING_DIR_CHINESE.get(lighting.get("direction", ""), "")
    shadows = _clean_prompt_fragment(lighting.get("shadow_behavior", ""))

    if source and direction:
        light_parts.append(f"{source}的{quality}{color}光{direction}照射")
    elif quality and color:
        light_parts.append(f"{quality}{color}光线")
    if shadows:
        light_parts.append(f"，{shadows}")

    light_desc = "".join(light_parts) if light_parts else ""

    # ── Segment 5: Camera technical suffix
    tag = frame.get("formula_tag", "F07")
    lens_spec, shot_desc = FORMULA_LENS.get(tag, ("50mm T2.0", "Medium shot"))
    comp = frame.get("composition", {})
    if comp.get("lens"):
        lens_spec = comp["lens"]

    # Pick film stock from mood
    mood = (scene.get("mood_keywords") or ["neutral"])[0]
    film = FILM_STOCK.get("warm" if mood in ("intimate", "warm", "hopeful", "romantic") else
                          "cool" if mood in ("tense", "fearful", "cold") else
                          "dramatic" if mood in ("dramatic", "hostile", "intense") else
                          "neutral", FILM_STOCK["neutral"])

    camera_suffix = f"Camera: ARRI Alexa, Cooke S4 {lens_spec}, {film}. {shot_desc}."

    # ── Segment 6: Anti-CG + imperfection anchors
    materials = env.get("materials_present", [])
    imperfections = []
    for mat in materials[:2]:
        for key, anchor in MATERIAL_IMPERFECTION.items():
            if key in mat.lower():
                imperfections.append(anchor)
                break
    if not imperfections:
        imperfections.append("银盐颗粒")  # Default: film grain
    imperfections.append("镜头边缘轻微暗角")  # Always: lens vignetting

    anti_cg = "，".join(imperfections) + "。非数码渲染，非CG，非插画。画面内无任何文字。"

    # ── Continuity prefix
    continuity_prefix = ""
    if frame.get("continuity_chain"):
        continuity_prefix = "同一场景，保持环境光线一致。"

    # ── Assemble full prompt
    segments = [s.rstrip("。") for s in [scene_desc, char_desc, env_desc, light_desc] if s]
    chinese_body = "。".join(segments)
    chinese_body = f"{chinese_body}。" if chinese_body else ""
    full_prompt = f"{style_prefix}{continuity_prefix}{chinese_body}{camera_suffix} {anti_cg}".strip()

    # ── Reference images
    ref_images = resolve_ref_images(graph, frame_id, project_dir=project_dir)

    # ── Size from aspect ratio
    ar = graph.project.aspect_ratio
    size_map = {"16:9": "landscape_16_9", "9:16": "portrait_9_16", "4:3": "landscape_4_3", "1:1": "square_hd"}
    size = size_map.get(ar, "landscape_16_9")

    return {
        "frame_id": frame_id,
        "prompt": full_prompt,
        "ref_images": ref_images,
        "size": size,
        "out_path": f"frames/composed/{frame_id}_gen.png",
        "formula_tag": tag,
        "style_prefix_used": style_prefix,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# VIDEO PROMPT ASSEMBLY
# ═══════════════════════════════════════════════════════════════════════════════


def assemble_video_prompt(graph: NarrativeGraph, frame_id: str) -> dict:
    """Build a video generation prompt for a frame (grok-video only).

    Returns dict with:
        prompt: str — the full video prompt (dialogue included in AUDIO section)
        duration: int — clip duration in seconds (from Morpheus or formula heuristic)
        target_api: str — always "grok-video"
        input_image_path: str
        dialogue_line: str or None — raw dialogue text if present
        action_summary: str — concise action description
        frame_id, scene_id, sequence_index
    """
    ctx = get_frame_context(graph, frame_id)
    frame = ctx["frame"]
    scene = ctx["scene"] or {}
    visual = ctx["visual"]

    style_prefix = _normalize_style_prefix(visual.get("style_prefix") or MEDIA_STYLE_PREFIX.get(
        visual.get("media_type", "live_action"), MEDIA_STYLE_PREFIX["live_action"]
    ))
    # Replace "still"/"photo" words that freeze video output
    style_prefix = style_prefix.replace("still,", "frame,").replace("photograph", "film")
    style_prefix = style_prefix.replace("Photorealistic cinematic still",
                                         "Cinematic realism, cinematic frame")

    tag = frame.get("formula_tag", "F07")
    shot_type, camera_default, motion_focus = FORMULA_VIDEO.get(
        tag, ("Medium shot", "Static", "General motion")
    )

    # ── Action summary (Morpheus-authored, concise physical action)
    action_summary = frame.get("action_summary", "")

    # ── Environmental motion
    env = frame.get("environment", {})
    atmo = env.get("atmosphere", {})
    env_motion_parts = []
    if atmo.get("ambient_motion"):
        env_motion_parts.append(atmo["ambient_motion"])
    if atmo.get("particles"):
        env_motion_parts.append(f"{atmo['particles']} drifting in the air")
    if atmo.get("weather"):
        env_motion_parts.append(f"{atmo['weather']} falling")
    env_motion = ". ".join(env_motion_parts) if env_motion_parts else "Subtle atmospheric movement."

    # ── Background
    bg = env.get("background_depth", "")
    bg_data = frame.get("background", {})
    bg_parts = []
    if bg:
        bg_parts.append(bg)
    if bg_data.get("visible_description"):
        bg_parts.append(bg_data["visible_description"])
    if bg_data.get("background_action"):
        bg_parts.append(bg_data["background_action"])
    bg_section = f"Background: {'. '.join(bg_parts)}." if bg_parts else ""

    # ── Camera motion
    comp = frame.get("composition", {})
    camera_move = comp.get("movement") or camera_default
    camera_section = f"Camera: {camera_move}."

    # ── Character performance (enriched with action_summary)
    perf_parts = []
    for cs in ctx.get("cast_states", []):
        if cs.get("frame_role") in ("referenced", None):
            continue
        name = _get_cast_name(ctx["cast"], cs["cast_id"])
        # Build physical appearance descriptor for video model identification
        appearance = _get_cast_appearance(ctx["cast"], cs)
        action = cs.get("action", "")
        emotion = cs.get("emotion", "")
        posture = cs.get("posture", "")
        eye_dir = cs.get("eye_direction", "")
        intensity = cs.get("emotion_intensity", "")
        screen_pos = cs.get("screen_position", "")
        looking_at = cs.get("looking_at", "")

        desc = f"{name} ({appearance})" if appearance else (name or "Character")
        if screen_pos:
            pos_label = screen_pos.replace("_", " ")
            desc += f" positioned at {pos_label}"
        if action:
            desc += f" {action}"
        if emotion:
            qual = f" ({intensity})" if intensity else ""
            desc += f", expression showing {emotion}{qual}"
        if posture and posture not in ("standing",):
            desc += f", {posture}"
        if looking_at:
            if looking_at == "camera":
                desc += ", looking at camera"
            elif looking_at == "distance":
                desc += ", gazing into the distance"
            else:
                look_name = _get_cast_name(ctx["cast"], looking_at) or looking_at
                desc += f", looking at {look_name}"
        elif eye_dir:
            desc += f", eyes {eye_dir}"
        perf_parts.append(desc)

    perf_section = ". ".join(perf_parts) if perf_parts else ""

    # If Morpheus provided an action_summary, prepend it — it's the directorial intent
    if action_summary:
        perf_section = f"{action_summary}. {perf_section}" if perf_section else action_summary

    # ── Blocking: start state (current frame) and end state (next frame)
    def _blocking_desc(cs_data: dict, cast_list: dict) -> str:
        """Build a compact blocking descriptor for one character in one frame."""
        parts = []
        pos = cs_data.get("screen_position", "")
        if pos:
            parts.append(pos.replace("_", " "))
        facing = cs_data.get("facing_direction", "")
        if facing:
            parts.append(f"facing {facing}")
        posture = cs_data.get("posture", "")
        if posture:
            parts.append(posture)
        looking = cs_data.get("looking_at", "")
        if looking:
            if looking == "camera":
                parts.append("looking at camera")
            elif looking == "distance":
                parts.append("looking into distance")
            else:
                look_name = _get_cast_name(cast_list, looking) or looking
                parts.append(f"looking at {look_name}")
        return ", ".join(parts) if parts else ""

    blocking_parts = []
    for cs in ctx.get("cast_states", []):
        if cs.get("frame_role") in ("referenced", None):
            continue
        name = _get_cast_name(ctx["cast"], cs["cast_id"])
        start_desc = _blocking_desc(cs, ctx["cast"])
        if start_desc:
            blocking_parts.append(f"{name} start: {start_desc}")

    # End state from next frame
    if frame.get("next_frame_id"):
        try:
            next_ctx = get_frame_context(graph, frame["next_frame_id"])
            for cs in ctx.get("cast_states", []):
                if cs.get("frame_role") in ("referenced", None):
                    continue
                name = _get_cast_name(ctx["cast"], cs["cast_id"])
                next_cs = None
                for ncs in next_ctx.get("cast_states", []):
                    if ncs.get("cast_id") == cs.get("cast_id"):
                        next_cs = ncs
                        break
                if next_cs:
                    end_desc = _blocking_desc(next_cs, ctx["cast"])
                    if end_desc:
                        blocking_parts.append(f"{name} end: {end_desc}")
        except Exception:
            pass  # Next frame not found — no end state

    blocking_section = ""
    if blocking_parts:
        blocking_section = "Blocking: " + ". ".join(blocking_parts) + "."

    # ── Emotional beat
    arc = frame.get("emotional_arc", "")
    beat_section = ""
    if arc:
        beat_map = {"rising": "Building tension.", "falling": "Release, exhale.",
                    "peak": "The moment everything changes.", "static": "Held breath.",
                    "release": "Resolution settling."}
        beat_section = beat_map.get(arc, "")

    # ── Dialogue handling — all frames use grok-video, dialogue goes in AUDIO section
    dialogue_nodes = ctx.get("dialogue", [])
    dialogue_text = ""
    dialogue_line_raw = None
    dialogue_line_all = []
    dialogue_delivery = ""
    primary_voice_tempo = ""
    duration = 5  # default

    if frame.get("is_dialogue") and dialogue_nodes:
        primary = dialogue_nodes[0]  # First dialogue node audible in this frame
        speaker_voice = _get_cast_voice_profile(ctx["cast"], primary.get("cast_id", ""))
        dialogue_line_all = [
            n.get("raw_line", "").strip()
            for n in dialogue_nodes
            if n.get("raw_line", "").strip()
        ]
        combined_line = " ".join(dialogue_line_all).strip()

        if combined_line:
            dialogue_line_raw = combined_line
            dialogue_text = f'Speaking: "{combined_line}"'

        dialogue_delivery, primary_voice_tempo = _build_dialogue_delivery(
            primary,
            speaker_voice,
        )

    # ── Audio section — always build for grok-video
    audio_section = ""
    audio_layers = []
    if dialogue_nodes:
        env_tags = dialogue_nodes[0].get("env_atmosphere", [])
        if env_tags:
            audio_layers.append(", ".join(env_tags))
    if not audio_layers:
        # Derive from environment
        if atmo.get("weather"):
            audio_layers.append(atmo["weather"])
        if atmo.get("ambient_motion"):
            audio_layers.append(atmo["ambient_motion"])

    if bg_data.get("background_sound"):
        audio_layers.append(bg_data["background_sound"])

    # Dialogue frames: dialogue text leads the AUDIO section
    if dialogue_text:
        env_audio = ", ".join(audio_layers) if audio_layers else ""
        audio_parts = [f"AUDIO: {dialogue_text}"]
        if dialogue_delivery:
            audio_parts.append(f"Voice delivery: {dialogue_delivery}")
        if env_audio:
            audio_parts.append(f"Ambient audio: {env_audio}")
        audio_section = ". ".join(audio_parts)
    elif audio_layers:
        audio_section = "AUDIO: " + ", ".join(audio_layers)

    # ── Duration: dialogue length estimation → Morpheus-authored → formula heuristics
    # grok-video generates audio natively — duration must fit the dialogue
    if frame.get("is_dialogue") and dialogue_line_all:
        duration = _estimate_dialogue_duration(
            dialogue_line_all,
            tempo=primary_voice_tempo,
            env_intensity=dialogue_nodes[0].get("env_intensity", ""),
        )
    else:
        morpheus_duration = frame.get("suggested_duration")
        if morpheus_duration and 3 <= morpheus_duration <= 15:
            duration = morpheus_duration
        else:
            duration_map = {
                "F07": 8, "F08": 4, "F18": 8, "F10": 5, "F12": 10, "F17": 10,
                "F01": 5, "F04": 5, "F05": 5, "F11": 4, "F03": 6,
            }
            duration = duration_map.get(tag, 5)

    # ── Assemble
    parts = [style_prefix.strip()]
    if env_motion:
        parts.append(env_motion)
    if bg_section:
        parts.append(bg_section)
    if camera_section:
        parts.append(camera_section)
    if perf_section:
        parts.append(perf_section)
    if blocking_section:
        parts.append(blocking_section)
    if beat_section:
        parts.append(beat_section)
    if audio_section:
        parts.append(audio_section)

    full_prompt = " ".join(parts)

    return {
        "frame_id": frame_id,
        "scene_id": frame.get("scene_id", ""),
        "sequence_index": frame.get("sequence_index", 0),
        "prompt": full_prompt,
        "duration": duration,
        "target_api": "grok-video",
        "input_image_path": frame.get("composed_image_path") or f"frames/composed/{frame_id}_gen.png",
        "dialogue_line": dialogue_line_raw,
        "voice_delivery": dialogue_delivery,
        "voice_tempo": primary_voice_tempo,
        "action_summary": action_summary,
        "formula_tag": tag,
        "shot_type": shot_type,
        "camera_motion": camera_move,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# CAST COMPOSITE & LOCATION PROMPTS
# ═══════════════════════════════════════════════════════════════════════════════


def assemble_composite_prompt(graph: NarrativeGraph, cast_id: str) -> dict:
    """Build a cast composite reference image prompt."""
    cast = graph.cast.get(cast_id)
    if not cast:
        raise KeyError(f"Cast {cast_id} not found")

    style_prefix = _normalize_style_prefix(graph.project.visual.style_prefix or MEDIA_STYLE_PREFIX.get(
        graph.project.visual.media_type, MEDIA_STYLE_PREFIX["live_action"]
    ))

    identity = cast.identity
    parts = [style_prefix + "Full body character portrait, head to toe visible."]

    # Age, ethnicity, gender, build
    demo = []
    if identity.age_descriptor:
        demo.append(identity.age_descriptor)
    if identity.ethnicity:
        demo.append(identity.ethnicity)
    if identity.gender:
        demo.append(identity.gender)
    if identity.build:
        demo.append(f"{identity.build} build")
    if demo:
        parts.append(" ".join(demo) + ".")

    # Hair
    hair = []
    if identity.hair_color:
        hair.append(identity.hair_color)
    if identity.hair_length:
        hair.append(identity.hair_length)
    if identity.hair_style:
        hair.append(identity.hair_style)
    hair.append("hair")
    if any([identity.hair_color, identity.hair_length, identity.hair_style]):
        parts.append(" ".join(hair) + ".")

    # Skin
    if identity.skin:
        parts.append(f"{identity.skin} skin.")

    # Wardrobe
    wardrobe_source = identity.wardrobe_description or (", ".join(identity.clothing) if identity.clothing else "")
    wardrobe = _clean_prompt_fragment(wardrobe_source)
    if wardrobe:
        parts.append(f"Wearing {wardrobe}.")

    # Footwear
    if identity.footwear:
        parts.append(f"Footwear: {identity.footwear}.")

    parts.append("Neutral dark background, soft key light from upper left with rim light from behind, three-quarter view, standing pose.")

    return {
        "cast_id": cast_id,
        "prompt": " ".join(parts),
        "size": "portrait_9_16",
        "out_path": f"cast/composites/{cast_id}_ref.png",
    }


def assemble_location_prompt(graph: NarrativeGraph, location_id: str) -> dict:
    """Build a location establishing shot prompt."""
    loc = graph.locations.get(location_id)
    if not loc:
        raise KeyError(f"Location {location_id} not found")

    style_prefix = _normalize_style_prefix(graph.project.visual.style_prefix or MEDIA_STYLE_PREFIX.get(
        graph.project.visual.media_type, MEDIA_STYLE_PREFIX["live_action"]
    ))

    # Find first scene that uses this location for mood
    mood = ""
    for sid in loc.scenes_used[:1]:
        scene = graph.scenes.get(sid)
        if scene and scene.mood_keywords:
            mood = ", ".join(scene.mood_keywords)

    parts = [
        style_prefix + "Cinematic wide establishing shot.",
        f"{loc.name}: {_clean_prompt_fragment(loc.description)}." if loc.description else f"{loc.name}.",
    ]
    if loc.atmosphere:
        parts.append(_clean_prompt_fragment(loc.atmosphere) + ".")
    if mood:
        parts.append(f"Mood: {mood}.")
    parts.append("No characters, environmental focus, professional cinematography composition.")

    ar = graph.project.aspect_ratio
    size_map = {"16:9": "landscape_16_9", "9:16": "portrait_9_16", "4:3": "landscape_4_3", "1:1": "square_hd"}

    return {
        "location_id": location_id,
        "prompt": " ".join(parts),
        "size": size_map.get(ar, "landscape_16_9"),
        "out_path": f"locations/primary/{location_id}.png",
    }


def assemble_prop_prompt(graph: NarrativeGraph, prop_id: str) -> dict:
    """Build a prop reference image prompt."""
    prop = graph.props.get(prop_id)
    if not prop:
        raise KeyError(f"Prop {prop_id} not found")

    style_prefix = _normalize_style_prefix(graph.project.visual.style_prefix or MEDIA_STYLE_PREFIX.get(
        graph.project.visual.media_type, MEDIA_STYLE_PREFIX["live_action"]
    ))

    parts = [
        style_prefix + f"Detailed product-shot style image of {prop.name}.",
        _clean_prompt_fragment(prop.description) + "." if prop.description else "",
        "Centered composition, clean presentation, slight dramatic lighting.",
    ]

    ar = graph.project.aspect_ratio
    size_map = {"16:9": "landscape_16_9", "9:16": "portrait_9_16", "4:3": "landscape_4_3", "1:1": "square_hd"}

    return {
        "prop_id": prop_id,
        "prompt": " ".join(p for p in parts if p),
        "size": size_map.get(ar, "landscape_16_9"),
        "out_path": f"props/generated/{prop_id}.png",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# REFERENCE IMAGE RESOLUTION
# ═══════════════════════════════════════════════════════════════════════════════


def resolve_ref_images(graph: NarrativeGraph, frame_id: str, project_dir: str | Path | None = None) -> list[str]:
    """Build the reference image list for a frame generation call."""
    frame = graph.frames.get(frame_id)
    if not frame:
        return []

    base = Path(project_dir) if project_dir else Path(".")
    refs: list[str] = []

    # 0. Continuity chain: previous composed frame FIRST.
    if frame.continuity_chain and frame.previous_frame_id:
        prev = graph.frames.get(frame.previous_frame_id)
        if prev:
            prev_path = _existing_project_path(
                base,
                prev.composed_image_path or f"frames/composed/{prev.frame_id}_gen.png",
            )
            _append_unique_ref(refs, prev_path)

    # 1. Chain storyboard reference — one multi-panel image per continuity chain.
    _append_unique_ref(refs, _find_storyboard_ref(base, frame_id))

    # 2. Cast composites (max 4-5)
    cast_ids_in_frame = [cs.cast_id for cs in frame.cast_states
                         if cs.frame_role not in ("referenced",)]
    for cid in cast_ids_in_frame[:5]:
        cast = graph.cast.get(cid)
        if cast:
            # Check if frame has an active state variant with its own image
            frame_cs = None
            for cs in frame.cast_states:
                if cs.cast_id == cid:
                    frame_cs = cs
                    break
            variant_path = resolve_cast_variant_image_path(cast, frame_cs)
            if variant_path:
                _append_unique_ref(refs, _existing_project_path(base, variant_path))
            else:
                _append_unique_ref(refs, _existing_project_path(base, cast.composite_path))

    # 3. Location primary image
    if frame.location_id:
        loc = graph.locations.get(frame.location_id)
        if loc and loc.primary_image_path:
            _append_unique_ref(refs, _existing_project_path(base, loc.primary_image_path))

    # 4. Prop reference images (max 3, avoid exceeding 14-image cap)
    if frame.prop_states:
        for ps in frame.prop_states[:3]:
            prop = graph.props.get(ps.prop_id)
            if prop and prop.image_path:
                _append_unique_ref(refs, _existing_project_path(base, prop.image_path))

    return refs


# ═══════════════════════════════════════════════════════════════════════════════
# BATCH ASSEMBLY — Write all prompts to disk
# ═══════════════════════════════════════════════════════════════════════════════


def get_continuity_chains(graph: NarrativeGraph) -> list[list[str]]:
    """Extract all continuity chains from the graph's frame order.

    Each chain is a list of frame IDs sharing the same scene+location
    in an unbroken sequence.
    """
    chains: list[list[str]] = []
    current: list[str] = []
    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue
        if frame.continuity_chain and current:
            current.append(fid)
        else:
            if current:
                chains.append(current)
            current = [fid]
    if current:
        chains.append(current)
    return chains


def assemble_chain_storyboard_prompt(graph: NarrativeGraph, chain: list[str], chain_index: int) -> dict:
    """Build a single multi-panel storyboard prompt for one continuity chain.

    One storyboard image per continuity chain. Every frame in the chain
    becomes a numbered panel in a single image, following the template:
        "Create a multiple frame storyboard depicting the events in this
         scene, there has to be X frames. Frame 1: "prompt". Frame 2: "prompt"..."
    """
    frame_ids = list(chain)
    if not frame_ids:
        raise ValueError(f"Empty chain {chain_index}")

    first_frame = graph.frames[frame_ids[0]]
    scene_id = first_frame.scene_id
    location_id = first_frame.location_id
    scene = graph.scenes.get(scene_id)
    loc = graph.locations.get(location_id) if location_id else None

    visual = graph.project.visual
    style_prefix = _normalize_style_prefix(visual.style_prefix or MEDIA_STYLE_PREFIX.get(
        visual.media_type, MEDIA_STYLE_PREFIX["live_action"]
    ))

    # Build frame descriptions — one panel per frame in the scene
    panels = []
    for i, fid in enumerate(frame_ids):
        frame = graph.frames[fid]
        beat = _clean_prompt_fragment(frame.narrative_beat or frame.action_summary or "Visual beat")
        if len(beat) > 200:
            beat = beat[:197] + "..."
        panels.append(f'Frame {i + 1}: "{beat}".')

    n = len(panels)
    panel_text = " ".join(panels)

    # Cast across the whole scene
    cast_in_scene: list[str] = []
    for fid in frame_ids:
        frame = graph.frames[fid]
        for cs in frame.cast_states:
            if cs.cast_id not in cast_in_scene and cs.frame_role not in ("referenced",):
                cast_in_scene.append(cs.cast_id)

    cast_descs = []
    for cid in cast_in_scene[:6]:
        cast = graph.cast.get(cid)
        if cast:
            identity = cast.identity
            desc = f"{cast.name}, {identity.age_descriptor or ''} {identity.gender or ''}"
            if identity.wardrobe_description:
                desc += f", {_clean_prompt_fragment(identity.wardrobe_description)}"
            cast_descs.append(desc.strip(", "))
    cast_text = "; ".join(cast_descs) if cast_descs else ""

    loc_text = f"{loc.name}: {_clean_prompt_fragment(loc.description)}" if loc else ""

    mood_text = ""
    if scene and scene.mood_keywords:
        mood_text = ", ".join(scene.mood_keywords)

    # Assemble prompt — exact template requested
    prompt_parts = [
        f"{style_prefix}Create a multiple frame storyboard depicting the events in this scene. There must be {n} frames.",
        "Use the reference images to keep characters, wardrobe, and location consistent across every panel.",
        panel_text,
    ]
    if cast_text:
        prompt_parts.append(f"Characters: {cast_text}")
    if loc_text:
        prompt_parts.append(f"Setting: {loc_text}")
    if mood_text:
        prompt_parts.append(f"Mood: {mood_text}")

    full_prompt = "\n".join(prompt_parts)

    # Reference images: cast (with scene-appropriate variants) + location
    ref_images: list[str] = []
    for cid in cast_in_scene[:4]:
        cast = graph.cast.get(cid)
        if not cast:
            continue
        matched_state = False
        for cs in first_frame.cast_states:
            if cs.cast_id == cid:
                matched_state = True
                variant_path = resolve_cast_variant_image_path(cast, cs)
                if variant_path:
                    ref_images.append(variant_path)
                else:
                    ref_images.append(cast.composite_path or "")
                break
        if not matched_state:
            ref_images.append(cast.composite_path or "")
    if loc and loc.primary_image_path:
        ref_images.append(loc.primary_image_path)
    ref_images = list(dict.fromkeys(r for r in ref_images if r))

    chain_label = f"chain_{chain_index:02d}_{frame_ids[0]}_to_{frame_ids[-1]}"
    return {
        "chain_index": chain_index,
        "scene_id": scene_id,
        "location_id": location_id,
        "prompt": full_prompt,
        "ref_images": ref_images,
        "size": "landscape_16_9",
        "out_path": f"frames/storyboards/{chain_label}_storyboard.png",
        "frame_ids": frame_ids,
        "frame_count": n,
    }


def assemble_all_prompts(graph: NarrativeGraph, project_dir: str | Path) -> dict:
    """Assemble all image + video prompts and write to disk.

    Writes:
        frames/prompts/{frame_id}_image.json
        video/prompts/{frame_id}_video.json
        cast/prompts/{cast_id}_composite.json
        locations/prompts/{location_id}_location.json
        props/prompts/{prop_id}_prop.json

    Returns summary dict.
    """
    project_dir = Path(project_dir)
    frame_prompt_dir = project_dir / "frames" / "prompts"
    video_prompt_dir = project_dir / "video" / "prompts"
    cast_prompt_dir = project_dir / "cast" / "prompts"
    loc_prompt_dir = project_dir / "locations" / "prompts"
    prop_prompt_dir = project_dir / "props" / "prompts"
    storyboard_prompt_dir = project_dir / "frames" / "storyboard_prompts"

    for d in [frame_prompt_dir, video_prompt_dir, cast_prompt_dir, loc_prompt_dir, prop_prompt_dir, storyboard_prompt_dir]:
        d.mkdir(parents=True, exist_ok=True)

    counts = {"image_prompts": 0, "video_prompts": 0, "composite_prompts": 0,
              "location_prompts": 0, "prop_prompts": 0, "storyboard_prompts": 0}

    # Frame prompts
    for frame_id in graph.frame_order:
        try:
            img = assemble_image_prompt(graph, frame_id, project_dir=project_dir)
            (frame_prompt_dir / f"{frame_id}_image.json").write_text(
                json.dumps(img, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["image_prompts"] += 1

            vid = assemble_video_prompt(graph, frame_id)
            (video_prompt_dir / f"{frame_id}_video.json").write_text(
                json.dumps(vid, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["video_prompts"] += 1
        except Exception as e:
            print(f"WARNING: Failed to assemble prompts for {frame_id}: {e}")

    # Cast composite prompts
    for cast_id in graph.cast:
        try:
            cp = assemble_composite_prompt(graph, cast_id)
            (cast_prompt_dir / f"{cast_id}_composite.json").write_text(
                json.dumps(cp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["composite_prompts"] += 1
        except Exception as e:
            print(f"WARNING: Failed to assemble composite for {cast_id}: {e}")

    # Location prompts
    for loc_id in graph.locations:
        try:
            lp = assemble_location_prompt(graph, loc_id)
            (loc_prompt_dir / f"{loc_id}_location.json").write_text(
                json.dumps(lp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["location_prompts"] += 1
        except Exception as e:
            print(f"WARNING: Failed to assemble location for {loc_id}: {e}")

    # Prop prompts
    for prop_id in graph.props:
        try:
            pp = assemble_prop_prompt(graph, prop_id)
            (prop_prompt_dir / f"{prop_id}_prop.json").write_text(
                json.dumps(pp, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["prop_prompts"] += 1
        except Exception as e:
            print(f"WARNING: Failed to assemble prop for {prop_id}: {e}")

    # Chain storyboard prompts — one multi-panel image per continuity chain.
    # Single-frame chains are skipped (no storyboard needed for 1 frame).
    chains = get_continuity_chains(graph)
    for i, chain in enumerate(chains):
        if len(chain) < 2:
            continue
        try:
            sb = assemble_chain_storyboard_prompt(graph, chain, i + 1)
            chain_label = f"chain_{i + 1:02d}_{chain[0]}_to_{chain[-1]}"
            (storyboard_prompt_dir / f"{chain_label}_storyboard.json").write_text(
                json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            counts["storyboard_prompts"] += 1
        except Exception as e:
            print(f"WARNING: Failed to assemble storyboard for chain {i + 1}: {e}")

    return counts


# ═══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _get_cast_name(cast_list: list[dict], cast_id: str) -> str:
    """Find cast name from context cast list."""
    for c in cast_list:
        if c.get("cast_id") == cast_id:
            return c.get("name", "")
    return ""


def _get_cast_appearance(cast_list: list[dict], cast_state: dict) -> str:
    """Build a brief physical appearance descriptor for video model identification."""
    for c in cast_list:
        if c.get("cast_id") == cast_state.get("cast_id"):
            identity = c.get("identity", {})
            parts = []
            if identity.get("age_descriptor"):
                parts.append(identity["age_descriptor"])
            if identity.get("ethnicity"):
                parts.append(identity["ethnicity"])
            if identity.get("gender"):
                parts.append(identity["gender"])
            if identity.get("build"):
                parts.append(f"{identity['build']} build")
            if identity.get("hair_color") and identity.get("hair_length"):
                parts.append(f"{identity['hair_color']} {identity['hair_length']} hair")
            elif identity.get("hair_color"):
                parts.append(f"{identity['hair_color']} hair")
            if identity.get("skin"):
                parts.append(f"{identity['skin']} skin")
            # Use current clothing from frame state if available, else identity wardrobe
            clothing = cast_state.get("clothing_current", [])
            if not clothing and identity.get("wardrobe_description"):
                parts.append(f"wearing {identity['wardrobe_description']}")
            elif clothing:
                parts.append(f"wearing {', '.join(clothing[:2])}")
            return ", ".join(parts)
    return ""


def _get_cast_voice_profile(cast_list: list[dict], cast_id: str) -> dict:
    """Return structured voice metadata plus prose voice notes for a cast member."""
    for c in cast_list:
        if c.get("cast_id") == cast_id:
            voice = c.get("voice") or {}
            return {
                "voice_description": voice.get("voice_description", ""),
                "tone": voice.get("tone", ""),
                "pitch": voice.get("pitch", ""),
                "accent": voice.get("accent", ""),
                "delivery_style": voice.get("delivery_style", ""),
                "tempo": voice.get("tempo", ""),
                "emotional_range": voice.get("emotional_range", ""),
                "vocal_style": voice.get("vocal_style", ""),
                "voice_notes": c.get("voice_notes", ""),
            }
    return {}


def _build_dialogue_delivery(dialogue_node: dict, speaker_voice: dict) -> tuple[str, str]:
    """Compose a concise delivery string for native-audio video generation."""
    performance_direction = (dialogue_node.get("performance_direction") or "").strip()
    delivery_style = (
        speaker_voice.get("delivery_style")
        or speaker_voice.get("vocal_style")
        or _summarize_voice_notes(speaker_voice.get("voice_notes", ""))
    )
    tone = (speaker_voice.get("tone") or "").strip()
    pitch = (speaker_voice.get("pitch") or "").strip()
    accent = (speaker_voice.get("accent") or "").strip()
    env_intensity = (dialogue_node.get("env_intensity") or "").strip()
    env_distance = (dialogue_node.get("env_distance") or "").strip()
    tempo = (
        speaker_voice.get("tempo")
        or _infer_voice_tempo(
            performance_direction,
            delivery_style,
            speaker_voice.get("voice_notes", ""),
            env_intensity,
        )
    ).strip()

    parts: list[str] = []
    for value in (
        performance_direction,
        delivery_style,
        tone,
        pitch,
        accent,
        f"{tempo} tempo" if tempo else "",
        f"{env_intensity} projection" if env_intensity else "",
        f"{env_distance} distance" if env_distance else "",
    ):
        cleaned = _normalize_ws(value)
        if cleaned and not _delivery_fragment_redundant(cleaned, parts):
            parts.append(cleaned)
    return ", ".join(parts), tempo


def _summarize_voice_notes(voice_notes: str) -> str:
    """Trim freeform voice notes into a short prompt-safe phrase."""
    cleaned = _normalize_ws(voice_notes)
    if not cleaned:
        return ""
    first_clause = re.split(r"[.;:\n]+", cleaned, maxsplit=1)[0].strip()
    words = first_clause.split()
    if len(words) > 12:
        first_clause = " ".join(words[:12])
    return first_clause


def _infer_voice_tempo(*signals: str) -> str:
    """Infer broad tempo buckets from performance and voice hints."""
    combined = " ".join(_normalize_ws(signal).lower() for signal in signals if signal)
    if not combined:
        return "measured"
    if any(token in combined for token in ("rapid", "fast", "hurried", "urgent", "breathless", "rushed", "clipped", "shouting", "shout", "yelling", "energetic")):
        return "fast"
    if any(token in combined for token in ("slow", "measured", "deliberate", "careful", "whisper", "quiet", "soft")):
        return "slow"
    return "measured"


def _estimate_dialogue_duration(lines: list[str], tempo: str = "", env_intensity: str = "") -> int:
    """Estimate clip duration for native-audio video generation."""
    cleaned_lines = [_normalize_ws(line) for line in lines if _normalize_ws(line)]
    if not cleaned_lines:
        return 5

    combined = " ".join(cleaned_lines)
    if _count_sentences(combined) > 1:
        return 15

    units = max(_count_dialogue_units(combined), 1)
    tempo_lower = (tempo or "").lower()
    env_lower = (env_intensity or "").lower()
    units_per_second = 2.6

    if "fast" in tempo_lower:
        units_per_second = 3.4
    elif any(token in tempo_lower for token in ("slow", "measured", "deliberate")):
        units_per_second = 2.0

    if any(token in env_lower for token in ("whisper", "quiet", "soft")):
        units_per_second = min(units_per_second, 2.2)
    elif any(token in env_lower for token in ("loud", "shouting", "shout", "yelling")):
        units_per_second = max(units_per_second, 3.0)

    return max(4, min(15, math.ceil(units / units_per_second) + 2))


def _count_sentences(text: str) -> int:
    """Count sentence-like segments in dialogue text."""
    segments = [segment for segment in re.split(r"[.!?。！？]+", _normalize_ws(text)) if segment.strip()]
    return len(segments)


def _count_dialogue_units(text: str) -> int:
    """Estimate spoken units across alphabetic and CJK dialogue."""
    cleaned = _normalize_ws(text)
    if not cleaned:
        return 0
    word_count = len(re.findall(r"\b[\w']+\b", cleaned))
    cjk_count = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", cleaned))
    return word_count + math.ceil(cjk_count / 2)


def _normalize_ws(text: str) -> str:
    """Collapse repeated whitespace for prompt-safe fragments."""
    return re.sub(r"\s+", " ", text or "").strip()


def _delivery_fragment_redundant(candidate: str, existing_parts: list[str]) -> bool:
    """Skip delivery fragments that substantially repeat existing phrasing."""
    candidate_lower = candidate.lower()
    candidate_words = {
        word for word in re.findall(r"[a-z']+", candidate_lower)
        if len(word) > 2
    }
    for existing in existing_parts:
        existing_lower = existing.lower()
        if candidate_lower in existing_lower or existing_lower in candidate_lower:
            return True
        existing_words = {
            word for word in re.findall(r"[a-z']+", existing_lower)
            if len(word) > 2
        }
        if candidate_words and existing_words:
            overlap = candidate_words & existing_words
            overlap_ratio = len(overlap) / min(len(candidate_words), len(existing_words))
            if len(overlap) >= 2 and overlap_ratio >= 0.5:
                return True
    return False
