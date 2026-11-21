from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from media.ffmpeg_runner import run_ffmpeg

LOGGER = logging.getLogger(__name__)


MAX_VISUAL_REFERENCES = 14
VISUAL_REFERENCE_TYPES = {"cast", "location", "prop", "aesthetic"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
VISUAL_REFERENCE_MANIFEST_REL = Path("source_files") / "visual_references.md"


def _clean_text(value: Any, *, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].strip()


def _normalize_type(value: Any) -> str:
    text = _clean_text(value, limit=40).lower().replace("-", "_")
    aliases = {
        "aethetic": "aesthetic",
        "aesthetics": "aesthetic",
        "style": "aesthetic",
        "visual": "aesthetic",
        "character": "cast",
        "person": "cast",
        "place": "location",
        "sublocation": "location",
        "object": "prop",
    }
    text = aliases.get(text, text)
    return text if text in VISUAL_REFERENCE_TYPES else ""


def _project_relative_path(raw_path: Any) -> str:
    text = str(raw_path or "").split("?", 1)[0].replace("\\", "/").strip()
    text = text.lstrip("/")
    while text.startswith("./"):
        text = text[2:]
    if not text:
        return ""
    path = Path(text)
    if path.is_absolute() or ".." in path.parts:
        return ""
    if len(path.parts) == 1:
        path = Path("source_files") / path
    if not path.as_posix().startswith("source_files/"):
        return ""
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return ""
    return path.as_posix()


def normalize_visual_references(raw_refs: Any, *, project_dir: Path | None = None) -> list[dict[str, Any]]:
    """Normalize UI-authored visual reference seed records.

    The records stay intentionally soft: the user-provided name and type are
    hints for the outline agents, not forced entity ids.
    """

    if not isinstance(raw_refs, list):
        return []
    normalized: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for raw in raw_refs:
        if not isinstance(raw, dict):
            continue
        rel_path = _project_relative_path(raw.get("path") or raw.get("imagePath") or raw.get("projectPath"))
        if not rel_path or rel_path in seen_paths:
            continue
        if project_dir is not None:
            target = (project_dir / rel_path).resolve()
            root = project_dir.resolve()
            try:
                target.relative_to(root)
            except ValueError:
                continue
            if not target.exists() or not target.is_file():
                continue
        seen_paths.add(rel_path)
        label = _clean_text(raw.get("label") or raw.get("name") or raw.get("namebox"), limit=140)
        filename = _clean_text(raw.get("filename") or Path(rel_path).name, limit=180)
        ref_id = _clean_text(raw.get("id"), limit=80)
        if not ref_id:
            ref_id = f"visual_ref_{len(normalized) + 1:03d}"
        char_label = _clean_text(raw.get("characterLabel") or raw.get("character_label"), limit=140)
        labeled_path = _clean_text(raw.get("labeledPath") or raw.get("labeled_path"), limit=260)
        target_node = _clean_text(raw.get("target_node_id") or raw.get("targetNodeId"), limit=80)
        bypass_gen = bool(raw.get("bypass_generation") or raw.get("bypassGeneration", False))
        always_inc = bool(raw.get("alwaysInclude") or raw.get("always_include", False))

        item: dict[str, Any] = {
            "id": ref_id,
            "path": rel_path,
            "filename": filename or Path(rel_path).name,
            "label": label,
            "name": label,
            "type": _normalize_type(raw.get("type") or raw.get("kind")),
            "source": _clean_text(raw.get("source"), limit=40),
        }
        if char_label:
            item["characterLabel"] = char_label
            item["character_label"] = char_label
        if labeled_path:
            item["labeledPath"] = labeled_path
            item["labeled_path"] = labeled_path
        if target_node:
            item["target_node_id"] = target_node
        if bypass_gen:
            item["bypass_generation"] = True
        if always_inc:
            item["alwaysInclude"] = True
            item["always_include"] = True
        normalized.append(item)
        if len(normalized) >= MAX_VISUAL_REFERENCES:
            break
    return normalized


def visual_reference_image_records(project_dir: Path, refs: Any | None = None) -> list[dict[str, Any]]:
    normalized = normalize_visual_references(
        refs if refs is not None else (read_visual_references(project_dir) or []),
        project_dir=project_dir,
    )
    records: list[dict[str, Any]] = []
    for ref in normalized:
        target = (project_dir / ref["path"]).resolve()
        if not target.exists() or not target.is_file():
            continue
        record = dict(ref)
        record["abs_path"] = str(target)
        try:
            stat = target.stat()
            record["byte_size"] = stat.st_size
            record["mtime_ns"] = stat.st_mtime_ns
        except OSError:
            pass
        records.append(record)
    return records


def visual_reference_fingerprint(project_dir: Path, refs: Any | None = None) -> str:
    records = visual_reference_image_records(project_dir, refs)
    if not records:
        return ""
    digest = hashlib.sha256()
    for record in records:
        digest.update(str(record.get("id") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record.get("path") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record.get("label") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record.get("type") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record.get("byte_size") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(record.get("mtime_ns") or "").encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def read_visual_references(project_dir: Path) -> list[dict[str, Any]]:
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    try:
        onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(onboarding, dict):
        return []
    return normalize_visual_references(onboarding.get("visualReferences"), project_dir=project_dir)


def write_visual_references_markdown(project_dir: Path, refs: Any) -> Path:
    normalized = normalize_visual_references(refs, project_dir=project_dir)
    out_path = project_dir / VISUAL_REFERENCE_MANIFEST_REL
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# Visual Reference Seeds",
        "",
        "These operator-provided image references are soft seed data for the outline and frame agents.",
        "The same images are attached as multimodal inputs to Phase 1 model calls when the provider supports image input.",
        "Use each namebox and type as a hint, align it with the source text, and normalize or expand it into schema records only when coherent.",
        "Images may be unlabeled or untyped; infer visual qualities without inventing unrelated story subjects.",
        "",
    ]
    if not normalized:
        lines.append("No active visual references.")
    for ref in normalized:
        ref_lines = [
            f"## {ref['id']}",
            f"- namebox: {ref.get('label') or '(unlabeled)'}",
            f"- type_hint: {ref.get('type') or '(none)'}",
            f"- image_path: {ref['path']}",
            f"- filename: {ref.get('filename') or Path(ref['path']).name}",
        ]
        if ref.get("characterLabel"):
            ref_lines.append(f"- character_label: '{ref['characterLabel']}'")
        if ref.get("labeledPath"):
            ref_lines.append(f"- labeled_path: {ref['labeledPath']}")
        if ref.get("target_node_id"):
            ref_lines.append(f"- target_node_id: {ref['target_node_id']}")
        if ref.get("bypass_generation"):
            ref_lines.append("- bypass_generation: true (user-supplied reference)")
        ref_lines.extend(
            [
                "- handling: soft visual seed for cast, location, prop, aesthetic, world visual, and frame detail decisions.",
                "",
            ]
        )
        lines.extend(ref_lines)
    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return out_path


def apply_visual_references_to_onboarding(
    project_dir: Path,
    onboarding: dict[str, Any],
    raw_refs: Any,
    *,
    source: str = "onboarding",
) -> tuple[list[dict[str, Any]], list[Path]]:
    refs = normalize_visual_references(raw_refs, project_dir=project_dir)
    for ref in refs:
        if not ref.get("source"):
            ref["source"] = source
    previous_visual_paths = {
        ref["path"]
        for ref in normalize_visual_references(onboarding.get("visualReferences"))
        if ref.get("path")
    }
    onboarding["visualReferences"] = refs

    manifest_rel = VISUAL_REFERENCE_MANIFEST_REL.as_posix()
    source_files: list[str] = []
    for item in onboarding.get("sourceFiles") or []:
        if not isinstance(item, str) or not item.strip():
            continue
        rel_item = item.replace("\\", "/").strip()
        if rel_item in previous_visual_paths or rel_item == manifest_rel:
            continue
        source_files.append(rel_item)
    for ref in refs:
        if ref["path"] not in source_files:
            source_files.append(ref["path"])
    if manifest_rel not in source_files:
        source_files.append(manifest_rel)

    deduped: list[str] = []
    seen: set[str] = set()
    for item in source_files:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    onboarding["sourceFiles"] = deduped

    manifest_path = write_visual_references_markdown(project_dir, refs)
    return refs, [manifest_path.relative_to(project_dir)]


def find_system_font() -> str | None:
    """Find a standard readable TrueType font on Windows, Linux, or macOS."""
    candidates = (
        [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
        if os.name == "nt"
        else [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/Library/Fonts/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        ]
    )
    for c in candidates:
        if Path(c).is_file():
            return c
    return None


def filter_path_for_ffmpeg(p: str | Path) -> str:
    """Escape a path for safe use inside an ffmpeg filter argument."""
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def render_name_label(
    src: str | Path,
    name: str,
    out: str | Path,
    *,
    dry_run: bool = False,
) -> str:
    """Burn in character name tag on top-right: white box, black text, apostrophes.

    Matches ChatRight name-tag doctrine:
    - White background box
    - Black text
    - Name enclosed in apostrophes, e.g. 'Arthur'
    - Located top-right corner
    """
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Cannot render name label with empty name.")

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    font = find_system_font()
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as tf:
        tf.write(f"'{clean_name}'")
        text_file_path = tf.name

    try:
        esc_text = filter_path_for_ffmpeg(text_file_path)
        draw_parts = [
            f"textfile='{esc_text}'",
        ]
        if font:
            esc_font = filter_path_for_ffmpeg(font)
            draw_parts.append(f"fontfile='{esc_font}'")
        draw_parts.extend(
            [
                "fontcolor=black",
                "fontsize=h*0.045",
                "box=1",
                "boxcolor=white",
                "boxborderw=14",
                "x=w-tw-34",
                "y=34",
            ]
        )
        draw_filter = ":".join(draw_parts)
        args = [
            "-y",
            "-i",
            str(src),
            "-vf",
            f"drawtext={draw_filter}",
            "-frames:v",
            "1",
            str(out_path),
        ]
        run_ffmpeg(args, step_label="render_name_label", dry_run=dry_run)
    finally:
        try:
            os.unlink(text_file_path)
        except OSError:
            pass

    return str(out_path)


def tag_reference(
    project_dir: Path | str,
    ref_id_or_path: str,
    name: str,
    *,
    always_include: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Tag an existing visual reference with a character name and burn-in label.

    Generates the .tag-<slug>.png copy without touching the original source file.
    """
    root = Path(project_dir)
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Character name tag cannot be empty.")

    onboarding_path = root / "source_files" / "onboarding_config.json"
    onboarding: dict[str, Any] = {}
    if onboarding_path.is_file():
        try:
            onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
        except Exception:
            onboarding = {}

    raw_refs = onboarding.get("visualReferences") or []
    target_ref: dict[str, Any] | None = None
    target_idx: int = -1

    clean_target = str(ref_id_or_path).replace("\\", "/").strip()
    for idx, ref in enumerate(raw_refs):
        if not isinstance(ref, dict):
            continue
        p = str(ref.get("path") or "").replace("\\", "/").strip()
        i = str(ref.get("id") or "").strip()
        if clean_target in (p, i) or p.endswith(clean_target) or clean_target == Path(p).name:
            target_ref = ref
            target_idx = idx
            break

    if target_ref is None:
        raise ValueError(f"Visual reference not found for target: {ref_id_or_path}")

    rel_path = target_ref["path"]
    src_abs = (root / rel_path).resolve()
    if not dry_run and (not src_abs.exists() or not src_abs.is_file()):
        raise FileNotFoundError(f"Source image file does not exist: {src_abs}")

    slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "person"
    src_p = Path(rel_path)
    labeled_rel = f"{src_p.parent.as_posix()}/{src_p.stem}.tag-{slug}.png"
    labeled_abs = root / labeled_rel

    render_name_label(src_abs, clean_name, labeled_abs, dry_run=dry_run)

    target_ref["characterLabel"] = clean_name
    target_ref["character_label"] = clean_name
    target_ref["label"] = clean_name
    target_ref["name"] = clean_name
    target_ref["type"] = "cast"
    target_ref["labeledPath"] = labeled_rel
    target_ref["labeled_path"] = labeled_rel
    if always_include:
        target_ref["alwaysInclude"] = True
        target_ref["always_include"] = True

    raw_refs[target_idx] = target_ref
    onboarding["visualReferences"] = raw_refs

    source_files = list(onboarding.get("sourceFiles") or [])
    if labeled_rel not in source_files:
        source_files.append(labeled_rel)
    onboarding["sourceFiles"] = list(dict.fromkeys(source_files))

    onboarding_path.parent.mkdir(parents=True, exist_ok=True)
    onboarding_path.write_text(json.dumps(onboarding, indent=2), encoding="utf-8")

    # Sync with production state if it exists
    try:
        from pipeline.storyatom.production_state import load_production_state, save_production_state, set_artifact

        prod_state = load_production_state(root)
        cid = target_ref.get("target_node_id") or target_ref.get("id")
        if cid:
            set_artifact(
                prod_state,
                cid,
                image_artifact_id=labeled_rel,
                character_label=clean_name,
                source="user_dropbox_tagged",
                bypass_generation=True,
            )
            save_production_state(root, prod_state)
    except Exception:
        LOGGER.debug("Production state sync skipped or failed during tag_reference")

    write_visual_references_markdown(root, raw_refs)
    return target_ref


def ingest_user_reference(
    project_dir: Path | str,
    file_path: Path | str,
    *,
    name: str = "",
    ref_type: str = "cast",
    target_node_id: str | None = None,
    always_include: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Ingest a user-provided file into project source_files, bypass base generation, and tag if cast.

    Matches ChatRight drop-box intake:
    - User uploads photo/image/audio.
    - Assigned directly to Story Atom cast_, loc_, or prop_ node.
    - If cast/character, renders burned-in name tag copy (.tag-<slug>.png).
    - Sets bypass_generation = True in production state and onboarding config.
    """
    root = Path(project_dir)
    source_in = Path(file_path)
    clean_name = str(name or source_in.stem).strip()
    norm_type = _normalize_type(ref_type) or "cast"

    dest_dir = root / "source_files"
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest_file = dest_dir / source_in.name
    if source_in.resolve() != dest_file.resolve() and not dry_run:
        shutil.copy2(source_in, dest_file)

    rel_path = f"source_files/{source_in.name}"

    onboarding_path = root / "source_files" / "onboarding_config.json"
    onboarding: dict[str, Any] = {}
    if onboarding_path.is_file():
        try:
            onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
        except Exception:
            onboarding = {}

    raw_refs = onboarding.get("visualReferences") or []
    if not isinstance(raw_refs, list):
        raw_refs = []

    ref_id = str(target_node_id or f"user_ref_{len(raw_refs) + 1:03d}").strip()

    ref_entry: dict[str, Any] = {
        "id": ref_id,
        "path": rel_path,
        "filename": source_in.name,
        "label": clean_name,
        "name": clean_name,
        "type": norm_type,
        "source": "user_dropbox",
        "bypass_generation": True,
    }
    if target_node_id:
        ref_entry["target_node_id"] = target_node_id

    labeled_rel: str | None = None
    if norm_type == "cast" and clean_name and source_in.suffix.lower() in IMAGE_SUFFIXES:
        slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "person"
        labeled_filename = f"{source_in.stem}.tag-{slug}.png"
        labeled_dest = dest_dir / labeled_filename
        labeled_rel = f"source_files/{labeled_filename}"
        render_name_label(
            dest_file if not dry_run else source_in,
            clean_name,
            labeled_dest,
            dry_run=dry_run,
        )
        ref_entry["characterLabel"] = clean_name
        ref_entry["character_label"] = clean_name
        ref_entry["labeledPath"] = labeled_rel
        ref_entry["labeled_path"] = labeled_rel

    if always_include:
        ref_entry["alwaysInclude"] = True
        ref_entry["always_include"] = True

    # Replace if id already in raw_refs, else append
    replaced = False
    for i, existing in enumerate(raw_refs):
        if isinstance(existing, dict) and (existing.get("id") == ref_id or existing.get("path") == rel_path):
            raw_refs[i] = ref_entry
            replaced = True
            break
    if not replaced:
        raw_refs.append(ref_entry)

    onboarding["visualReferences"] = raw_refs

    # Ensure sourceFiles includes this file, tagged file, and manifest
    source_files = list(onboarding.get("sourceFiles") or [])
    if rel_path not in source_files:
        source_files.append(rel_path)
    if labeled_rel and labeled_rel not in source_files:
        source_files.append(labeled_rel)
    manifest_rel = VISUAL_REFERENCE_MANIFEST_REL.as_posix()
    if manifest_rel not in source_files:
        source_files.append(manifest_rel)
    onboarding["sourceFiles"] = list(dict.fromkeys(source_files))

    onboarding_path.write_text(json.dumps(onboarding, indent=2), encoding="utf-8")

    # Sync with production state
    try:
        from pipeline.storyatom.production_state import load_production_state, save_production_state, set_artifact

        prod_state = load_production_state(root)
        cid = target_node_id or ref_id
        set_artifact(
            prod_state,
            cid,
            image_artifact_id=labeled_rel or rel_path,
            character_label=clean_name if norm_type == "cast" else None,
            source="user_dropbox",
            bypass_generation=True,
        )
        save_production_state(root, prod_state)
    except Exception:
        LOGGER.debug("Production state sync skipped or failed during ingest_user_reference")

    write_visual_references_markdown(root, raw_refs)
    return ref_entry
