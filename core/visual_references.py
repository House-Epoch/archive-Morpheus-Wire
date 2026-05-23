from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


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
        normalized.append(
            {
                "id": ref_id,
                "path": rel_path,
                "filename": filename or Path(rel_path).name,
                "label": label,
                "name": label,
                "type": _normalize_type(raw.get("type") or raw.get("kind")),
                "source": _clean_text(raw.get("source"), limit=40),
            }
        )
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
        lines.extend(
            [
                f"## {ref['id']}",
                f"- namebox: {ref.get('label') or '(unlabeled)'}",
                f"- type_hint: {ref.get('type') or '(none)'}",
                f"- image_path: {ref['path']}",
                f"- filename: {ref.get('filename') or Path(ref['path']).name}",
                "- handling: soft visual seed for cast, location, prop, aesthetic, world visual, and frame detail decisions.",
                "",
            ]
        )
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
