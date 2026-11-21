"""Story Context Extraction and Caching for Morpheus Wire.

Bridges the Wave 3.5 Story Atom graph boundary into a clean, standalone,
locally cached context (story_context.json) used directly by the Native
Frame Director and Video Director.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("morpheus.directing.story_context")


@dataclass
class CastProfile:
    cid: str
    name: str
    description: str
    gender: str = ""
    age_id: str = ""
    eyes: str = ""
    hair: str = ""
    skin: str = ""
    clothing: str = ""
    role: str = ""
    disposition: str = ""
    branch: str = ""
    station: str = ""
    genotype: Any = field(default_factory=dict)
    primary_age_id: str = ""
    reference_image: Optional[str] = None


@dataclass
class LocationProfile:
    cid: str
    name: str
    description: str
    lighting: str = ""
    orbital: Dict[str, str] = field(default_factory=dict)
    facing: str = ""
    has_interior: Any = None
    has_exterior: Any = None
    entrance: Any = None
    reference_image: Optional[str] = None


@dataclass
class PropProfile:
    cid: str
    name: str
    description: str
    function: str = ""
    reference_image: Optional[str] = None


@dataclass
class DialogueLine:
    id: str
    speaker_id: str
    speaker_name: str
    text: str


@dataclass
class StoryEvent:
    cid: str
    seq: int
    line: str
    participants: List[str] = field(default_factory=list)
    cast_ids: List[str] = field(default_factory=list)
    location_id: Optional[str] = None
    prop_ids: List[str] = field(default_factory=list)
    dialogue: List[Dict[str, str]] = field(default_factory=list)
    movement_notes: List[str] = field(default_factory=list)


@dataclass
class StoryContext:
    project_id: str
    name: str
    scope: str
    media_style: str
    aspect_ratio: str
    synopsis: str = ""
    logline: str = ""
    premise: str = ""
    aesthetic: str = ""
    themes: str = ""
    cast: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    locations: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    props: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)
    variants: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    dialogue: List[Dict[str, Any]] = field(default_factory=list)
    # Creator-authored look, falling back to the registered media style prefix.
    media_style_prefix: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> StoryContext:
        return cls(
            project_id=data.get("project_id", ""),
            name=data.get("name", "Untitled"),
            scope=data.get("scope", "film"),
            media_style=data.get("media_style", "live_clear"),
            aspect_ratio=data.get("aspect_ratio", "16:9"),
            synopsis=data.get("synopsis", ""),
            logline=data.get("logline", ""),
            premise=data.get("premise", ""),
            aesthetic=data.get("aesthetic", ""),
            themes=data.get("themes", ""),
            cast=data.get("cast", {}),
            locations=data.get("locations", {}),
            props=data.get("props", {}),
            events=data.get("events", []),
            variants=data.get("variants", {}),
            dialogue=data.get("dialogue", []),
            media_style_prefix=data.get("media_style_prefix", ""),
        )


def _resolve_cast_reference(root: Path, cast_id: str, explicit: Optional[str] = None) -> Optional[str]:
    """Find local rendered reference image for a character."""
    for ref_dir in (root / "references" / "cast", root / "references" / "characters"):
        if ref_dir.is_dir():
            for f in (
                ref_dir / f"{cast_id}.png",
                ref_dir / f"{cast_id}_ref.png",
                ref_dir / f"{cast_id}.jpg",
            ):
                if f.is_file():
                    return f.relative_to(root).as_posix()
            matches = [
                m for m in ref_dir.glob(f"{cast_id}*.*")
                if m.is_file() and m.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                and not m.name.endswith("_source.png")
            ]
            if matches:
                return matches[0].relative_to(root).as_posix()

    # State/Composite variants
    composites_dir = root / "cast" / "composites"
    variants_dir = root / "cast" / "variants"
    if variants_dir.is_dir():
        for f in variants_dir.glob(f"{cast_id}*.png"):
            if f.is_file():
                return f.relative_to(root).as_posix()
    if composites_dir.is_dir():
        for f in [
            composites_dir / f"{cast_id}_ref.png",
            composites_dir / f"{cast_id}.png",
        ]:
            if f.is_file():
                return f.relative_to(root).as_posix()
        matches = list(composites_dir.glob(f"{cast_id}*.png"))
        if matches:
            return matches[0].relative_to(root).as_posix()

    if explicit:
        candidate = (root / explicit).resolve()
        if candidate.is_file() and candidate.is_relative_to(root.resolve()):
            return candidate.relative_to(root.resolve()).as_posix()
    return None


def _resolve_location_reference(root: Path, loc_id: str) -> Optional[str]:
    """Find local rendered reference plate for a location."""
    primary_dir = root / "locations" / "primary"
    variants_dir = root / "locations" / "variants"
    if primary_dir.is_dir():
        for f in [
            primary_dir / f"{loc_id}.png",
            primary_dir / f"{loc_id}_ref.png",
        ]:
            if f.is_file():
                return f.relative_to(root).as_posix()
        matches = list(primary_dir.glob(f"{loc_id}*.png"))
        if matches:
            return matches[0].relative_to(root).as_posix()

    ref_loc_dir = root / "references" / "locations"
    if ref_loc_dir.is_dir():
        for f in [
            ref_loc_dir / f"{loc_id}.png",
            ref_loc_dir / f"{loc_id}.jpg",
        ]:
            if f.is_file():
                return f.relative_to(root).as_posix()
        matches = list(ref_loc_dir.glob(f"{loc_id}*.*"))
        if matches:
            return matches[0].relative_to(root).as_posix()

    if variants_dir.is_dir():
        matches = list(variants_dir.glob(f"{loc_id}*.png"))
        if matches:
            return matches[0].relative_to(root).as_posix()
    return None


def _resolve_prop_reference(root: Path, prop_id: str) -> Optional[str]:
    """Find local rendered reference image for a prop."""
    gen_dir = root / "props" / "generated"
    variants_dir = root / "props" / "variants"
    if gen_dir.is_dir():
        for f in [gen_dir / f"{prop_id}.png", gen_dir / f"{prop_id}_ref.png"]:
            if f.is_file():
                return f.relative_to(root).as_posix()
        matches = list(gen_dir.glob(f"{prop_id}*.png"))
        if matches:
            return matches[0].relative_to(root).as_posix()

    ref_prop_dir = root / "references" / "props"
    if ref_prop_dir.is_dir():
        for f in [ref_prop_dir / f"{prop_id}.png", ref_prop_dir / f"{prop_id}.jpg"]:
            if f.is_file():
                return f.relative_to(root).as_posix()
    return None


def _variant_kind(cid: str) -> Optional[str]:
    # Order matters: "state_trigger_" starts with "state_".
    for prefix, kind in (
        ("state_trigger_", "state_trigger"),
        ("state_", "wardrobe_state"),
        ("age_", "age"),
        ("mode_", "prop_mode"),
        ("subloc_", "sublocation"),
    ):
        if cid.startswith(prefix):
            return kind
    return None


def _extract_variants(
    root: Path,
    graph_nodes: Dict[str, Dict[str, Any]] | None = None,
) -> Dict[str, Dict[str, Any]]:
    """The wave ≤3.5 variant nodes: wardrobe states, ages, prop modes, sublocations, state triggers.

    Read straight from the graph store so this works whether the graph handle or the DB
    fallback produced the rest of the context. Each entry names its owner and the moments
    it ``applies`` to — the data the references stage and the boards pick variants by.
    """
    from pipeline.directing.story_nodes import applies, load_nodes, owner

    out: Dict[str, Dict[str, Any]] = {}
    source_nodes = graph_nodes if graph_nodes is not None else load_nodes(root)
    for cid, node in sorted(source_nodes.items()):
        kind = _variant_kind(cid)
        if not kind:
            continue
        entry: Dict[str, Any] = {
            "cid": cid,
            "kind": kind,
            "owner": owner(node),
            "name": str(node.get("name") or ""),
            "applies": sorted(applies(node)),
        }
        for key in ("description", "wardrobe", "condition", "band", "appearance",
                    "face", "build", "height", "hair", "marks", "lighting", "trigger",
                    "facing", "entrance", "orbital", "radial", "has_interior", "has_exterior"):
            if node.get(key) not in (None, "", {}, []):
                entry[key] = node[key]
        physiology = node.get("physiological") if isinstance(node.get("physiological"), dict) else {}
        for key in ("face", "build", "height", "hair", "marks"):
            if not entry.get(key) and physiology.get(key) not in (None, ""):
                entry[key] = physiology[key]
        out[cid] = entry
    return out


_QUOTES = "\"'“”‘’«»"


def _spoken_text(text: str) -> str:
    """The words as spoken: a source's wrapping quotation marks are not part of the line."""
    text = str(text or "").strip()
    while len(text) > 1 and text[0] in _QUOTES and text[-1] in _QUOTES:
        text = text[1:-1].strip()
    return text


def _line_key(text: str) -> str:
    """Compare lines by their words, not by quotes, case or closing punctuation."""
    words = re.sub(r"[‘’]", "'", _spoken_text(text)).lower()
    return " ".join(words.split()).rstrip(".!?…,;: ")


def _extract_dialogue_roster(root: Path, events_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every spoken line in the world, with delivery and the moments it attaches to."""
    from pipeline.directing.story_nodes import load_nodes

    moment_map: Dict[str, List[str]] = {}
    for event in events_list:
        for line in event.get("dialogue") or []:
            if isinstance(line, dict) and line.get("id"):
                moment_map.setdefault(str(line["id"]), []).append(str(event.get("cid") or ""))

    roster: List[Dict[str, Any]] = []
    for cid, node in sorted(load_nodes(root).items()):
        if not (cid.startswith("dlg_") or cid.startswith("dlgx_")):
            continue
        text = str(node.get("text") or node.get("line") or node.get("source_quote") or "").strip()
        if not text:
            continue
        roster.append({
            "cid": cid,
            "kind": "expanded_dialogue" if cid.startswith("dlgx_") else "dialogue",
            "speaker_id": str(node.get("speaker") or ""),
            "speaker_name": str(node.get("speaker_display") or node.get("speaker") or ""),
            "text": text,
            "delivery": str(node.get("delivery") or ""),
            "tone": str(node.get("tone") or ""),
            "on_screen": bool(node.get("on_screen", not node.get("narration"))),
            "moments": moment_map.get(cid, []),
        })
    return roster


def extract_story_context(project_dir: Path | str) -> StoryContext:
    """Extract Wave 3.5 story graph into a structured StoryContext object."""
    root = Path(project_dir).resolve()
    manifest_file = root / "project.json"
    manifest: Dict[str, Any] = {}
    if manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    project_id = manifest.get("id", root.name)
    project_name = manifest.get("name", root.name)
    scope = manifest.get("scope", "film")
    media_style = manifest.get("media_style", "live_clear")
    from pipeline.media_style import resolve_media_style_prefix
    # The chosen style's sentence leads; the creator's look is direction, never a replacement.
    media_style_prefix = resolve_media_style_prefix(None, str(media_style or ""))
    aspect_ratio = manifest.get("aspect_ratio", "16:9")

    # Connect to Story Atom graph handle
    cast_map: Dict[str, Dict[str, Any]] = {}
    loc_map: Dict[str, Dict[str, Any]] = {}
    prop_map: Dict[str, Dict[str, Any]] = {}
    events_list: List[Dict[str, Any]] = []
    synopsis_text = ""
    logline_text = ""
    premise_text = ""
    aesthetic_text = ""
    themes_text = ""
    graph_variant_nodes: Dict[str, Dict[str, Any]] | None = None

    if (root / "story_context.json").is_file():
        try:
            existing_ctx = json.loads((root / "story_context.json").read_text(encoding="utf-8"))
            logline_text = existing_ctx.get("logline", "")
            premise_text = existing_ctx.get("premise", "")
            synopsis_text = existing_ctx.get("synopsis", "")
        except Exception:
            pass

    from pipeline.storyatom.graph_handle import StoryAtomGraph

    try:
        sa = StoryAtomGraph.open(root)
        graph_variant_nodes = {
            str(node.get("cid") or node.get("id")): node
            for prefix in ("age_", "state_", "state_trigger_", "mode_", "subloc_")
            for node in sa.nodes(prefix)
            if node.get("cid") or node.get("id")
        }

        # Synopsis / Aesthetics
        for s in sa.nodes("syn_"):
            f = s.get("fields") if isinstance(s.get("fields"), dict) else {}
            logline_text = f.get("logline") or s.get("logline") or logline_text
            premise_text = f.get("premise") or s.get("premise") or premise_text
            synopsis_text = f.get("synopsis") or s.get("synopsis") or s.get("text") or s.get("body") or s.get("line") or synopsis_text
        for a in sa.nodes("aes_"):
            aesthetic_text = a.get("text") or a.get("body") or a.get("line") or aesthetic_text
        for t in sa.nodes("thm_"):
            themes_text = t.get("text") or t.get("body") or t.get("line") or themes_text

        # Cast
        for c in sa.cast():
            cid = c.get("cid") or c.get("id")
            if not cid:
                continue
            color = c.get("phenotype") or c.get("color") or {}
            if not isinstance(color, dict):
                color = {}
            profile = CastProfile(
                cid=cid,
                name=c.get("name") or cid,
                description=c.get("description") or "",
                gender=c.get("gender") or "",
                age_id=c.get("primary_age_id") or "",
                eyes=color.get("eyes", ""),
                hair=color.get("hair", ""),
                skin=color.get("skin", ""),
                role=c.get("role", ""),
                disposition=c.get("disposition", ""),
                branch=str(c.get("branch") or ""),
                station=str(c.get("station") or ""),
                genotype=c.get("genotype") or {},
                primary_age_id=str(c.get("primary_age_id") or ""),
                reference_image=_resolve_cast_reference(root, cid),
            )
            cast_map[cid] = asdict(profile)

        # Locations
        for loc in sa.locations():
            lid = loc.get("cid") or loc.get("id")
            if not lid:
                continue
            orbital = loc.get("orbital") or loc.get("radial") or {}
            profile = LocationProfile(
                cid=lid,
                name=loc.get("name") or lid,
                description=loc.get("description") or "",
                lighting=loc.get("lighting") or "",
                orbital=orbital if isinstance(orbital, dict) else {},
                facing=str(loc.get("facing") or ""),
                has_interior=loc.get("has_interior"),
                has_exterior=loc.get("has_exterior"),
                entrance=loc.get("entrance"),
                reference_image=_resolve_location_reference(root, lid),
            )
            loc_map[lid] = asdict(profile)

        # Props
        for prp in sa.props():
            pid = prp.get("cid") or prp.get("id")
            if not pid:
                continue
            profile = PropProfile(
                cid=pid,
                name=prp.get("name") or pid,
                description=prp.get("description") or "",
                function=str(prp.get("function") or ""),
                reference_image=_resolve_prop_reference(root, pid),
            )
            prop_map[pid] = asdict(profile)

        # Chrono Events (chr_ nodes)
        chr_nodes = list(sa.nodes("chr_"))
        # Sort chronologically by lane_seq or cid
        chr_nodes.sort(key=lambda n: n.get("lane_seq", 0) or n.get("cid", ""))

        previous_lines: set[tuple[str, str]] = set()
        for i, node in enumerate(chr_nodes, start=1):
            cid = node.get("cid") or node.get("id") or f"chr_{i:04d}"
            participants = node.get("participants") or []
            cast_ids = [p for p in participants if p.startswith("cast_")]
            loc_ids = [p for p in participants if p.startswith("loc_")]
            prop_ids = [p for p in participants if p.startswith("prop_")]

            # Resolve attached dialogue
            dlgs: List[Dict[str, str]] = []
            spoken: set[tuple[str, str]] = set()
            for d_id in node.get("dialogue") or []:
                d_node = sa.node(d_id)
                if d_node:
                    text = _spoken_text(d_node.get("text") or d_node.get("line") or d_node.get("source_quote") or "")
                    speaker = d_node.get("speaker_display") or d_node.get("speaker") or ""
                    key = (str(d_node.get("speaker") or ""), _line_key(text))
                    # One line the sources restate (a pitch's premise and its beats, the chat) is one
                    # delivery: the same speaker saying the same words again in the very next moment is a
                    # second attestation, not a second take.
                    if key[1] and key in previous_lines:
                        spoken.add(key)
                        continue
                    spoken.add(key)
                    dlgs.append({
                        "id": d_id,
                        "text": text,
                        "speaker_id": d_node.get("speaker") or "",
                        "speaker_name": speaker,
                    })
            previous_lines = spoken

            events_list.append(asdict(StoryEvent(
                cid=cid,
                seq=i,
                line=node.get("line") or "",
                participants=participants,
                cast_ids=cast_ids,
                location_id=loc_ids[0] if loc_ids else None,
                prop_ids=prop_ids,
                dialogue=dlgs,
            )))

    except Exception as exc:
        logger.warning("Error opening StoryAtomGraph for %s: %s. Falling back to DB scan.", root, exc)
        # Direct DB scan fallback
        _extract_from_db(root, cast_map, loc_map, prop_map, events_list)

    context = StoryContext(
        project_id=project_id,
        name=project_name,
        scope=scope,
        media_style=media_style,
        media_style_prefix=media_style_prefix,
        aspect_ratio=aspect_ratio,
        synopsis=synopsis_text,
        logline=logline_text,
        premise=premise_text,
        aesthetic=aesthetic_text,
        themes=themes_text,
        cast=cast_map,
        locations=loc_map,
        props=prop_map,
        events=events_list,
        variants=_extract_variants(root, graph_variant_nodes),
        dialogue=_extract_dialogue_roster(root, events_list),
    )

    # Cache to story_context.json
    save_story_context(root, context)
    return context


def _extract_from_db(
    root: Path,
    cast_map: Dict[str, Any],
    loc_map: Dict[str, Any],
    prop_map: Dict[str, Any],
    events_list: List[Dict[str, Any]],
) -> None:
    """Fallback extractor querying SQLite store.db directly."""
    db_candidates = list(root.rglob("store.db"))
    if not db_candidates:
        return
    db_path = db_candidates[0]
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Cast
    cur.execute("SELECT cid, fields FROM nodes WHERE type = 'cast'")
    for cid, raw_fields in cur.fetchall():
        fields = json.loads(raw_fields) if raw_fields else {}
        color = fields.get("phenotype") or fields.get("color") or {}
        if not isinstance(color, dict):
            color = {}
        cast_map[cid] = asdict(CastProfile(
            cid=cid,
            name=fields.get("name") or cid,
            description=fields.get("description") or "",
            gender=fields.get("gender") or "",
            age_id=fields.get("primary_age_id") or "",
            eyes=color.get("eyes", ""),
            hair=color.get("hair", ""),
            skin=color.get("skin", ""),
            role=fields.get("role", ""),
            disposition=fields.get("disposition", ""),
            branch=str(fields.get("branch") or ""),
            station=str(fields.get("station") or ""),
            genotype=fields.get("genotype") or {},
            primary_age_id=str(fields.get("primary_age_id") or ""),
            reference_image=_resolve_cast_reference(root, cid),
        ))

    # Locations
    cur.execute("SELECT cid, fields FROM nodes WHERE type = 'loc'")
    for cid, raw_fields in cur.fetchall():
        fields = json.loads(raw_fields) if raw_fields else {}
        orbital = fields.get("orbital") or fields.get("radial") or {}
        loc_map[cid] = asdict(LocationProfile(
            cid=cid,
            name=fields.get("name") or cid,
            description=fields.get("description") or "",
            lighting=fields.get("lighting") or "",
            orbital=orbital if isinstance(orbital, dict) else {},
            facing=str(fields.get("facing") or ""),
            has_interior=fields.get("has_interior"),
            has_exterior=fields.get("has_exterior"),
            entrance=fields.get("entrance"),
            reference_image=_resolve_location_reference(root, cid),
        ))

    # Props
    cur.execute("SELECT cid, fields FROM nodes WHERE type = 'prop'")
    for cid, raw_fields in cur.fetchall():
        fields = json.loads(raw_fields) if raw_fields else {}
        prop_map[cid] = asdict(PropProfile(
            cid=cid,
            name=fields.get("name") or cid,
            description=fields.get("description") or "",
            function=str(fields.get("function") or ""),
            reference_image=_resolve_prop_reference(root, cid),
        ))

    # Dialogue Map
    dlg_cache: Dict[str, Dict[str, str]] = {}
    cur.execute("SELECT cid, type, fields FROM nodes WHERE type IN ('dlg', 'speech_tag') OR cid LIKE 'spk_%'")
    for cid, n_type, raw_fields in cur.fetchall():
        fields = json.loads(raw_fields) if raw_fields else {}
        text = fields.get("text") or fields.get("line") or fields.get("source_quote") or ""
        spk = fields.get("speaker_display") or fields.get("speaker") or ""
        dlg_cache[cid] = {
            "id": cid,
            "text": text,
            "speaker_id": fields.get("speaker", ""),
            "speaker_name": spk,
        }

    # Chrono events
    cur.execute("SELECT cid, fields FROM nodes WHERE type = 'chr' ORDER BY cid")
    for i, (cid, raw_fields) in enumerate(cur.fetchall(), start=1):
        fields = json.loads(raw_fields) if raw_fields else {}
        participants = fields.get("participants") or []
        cast_ids = [p for p in participants if p.startswith("cast_")]
        loc_ids = [p for p in participants if p.startswith("loc_")]
        prop_ids = [p for p in participants if p.startswith("prop_")]

        dlgs = []
        for d_id in fields.get("dialogue") or []:
            if d_id in dlg_cache:
                dlgs.append(dlg_cache[d_id])

        events_list.append(asdict(StoryEvent(
            cid=cid,
            seq=i,
            line=fields.get("line") or "",
            participants=participants,
            cast_ids=cast_ids,
            location_id=loc_ids[0] if loc_ids else None,
            prop_ids=prop_ids,
            dialogue=dlgs,
        )))
    conn.close()


def save_story_context(project_dir: Path | str, context: StoryContext) -> Path:
    """Save StoryContext as JSON to the project directory."""
    root = Path(project_dir).resolve()
    target = root / "story_context.json"
    temp_target = target.with_suffix(".tmp")
    temp_target.write_text(json.dumps(context.to_dict(), indent=2), encoding="utf-8")
    temp_target.replace(target)
    return target


def load_story_context(project_dir: Path | str, *, refresh: bool = False) -> StoryContext:
    """Load the cached context, or refresh it from the current project graph."""
    root = Path(project_dir).resolve()
    if refresh:
        return extract_story_context(root)
    target = root / "story_context.json"
    if target.is_file():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            context = StoryContext.from_dict(data)
            manifest_path = root / "project.json"
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                context.media_style = str(manifest.get("media_style") or "live_clear")
                from pipeline.media_style import resolve_media_style_prefix
                # The chosen style's sentence leads; the look is direction, never a replacement.
                context.media_style_prefix = resolve_media_style_prefix(None, context.media_style)
            return context
        except Exception as exc:
            logger.warning("Failed to parse %s: %s. Re-extracting.", target, exc)

    return extract_story_context(root)


def update_reference_paths(project_dir: Path | str) -> StoryContext:
    """Re-scan rendered reference images and update cached story context."""
    root = Path(project_dir).resolve()
    context = load_story_context(root)

    # Update cast references
    for cid, cast_info in context.cast.items():
        ref = _resolve_cast_reference(root, cid)
        if ref:
            cast_info["reference_image"] = ref

    # Update location references
    for lid, loc_info in context.locations.items():
        ref = _resolve_location_reference(root, lid)
        if ref:
            loc_info["reference_image"] = ref

    # Update prop references
    for pid, prop_info in context.props.items():
        ref = _resolve_prop_reference(root, pid)
        if ref:
            prop_info["reference_image"] = ref

    save_story_context(root, context)
    return context
