"""Project cover summary, poster generation, and manifest stamping."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from media.paths import cast_composite_candidates, location_primary_path, prop_image_path
from pipeline import project_runtime_config
from pipeline.llm.xai_client import DEFAULT_REASONING_MODEL, SyncXAIClient, build_prompt_cache_key
from pipeline.phase4_asset_validation import MIN_VALID_SIZE

PROJECT_COVER_REFRESHABLE_STATUSES = {"fallback", "healed_fallback"}
PROJECT_COVER_LOCK_STALE_SECONDS = 60 * 60 * 2


@dataclass(frozen=True)
class ProjectCoverContext:
    skills_dir: Path
    pipeline_run_id: str
    phase: str
    stream_subprocess: Callable[..., subprocess.CompletedProcess]
    log: Callable[..., None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    yellow: str = ""
    build_project_cover_summary: Callable[[Path], dict[str, Any]] | None = None
    sync_outputs: Callable[[Path, str], None] | None = None


def build_project_cover_context(
    *,
    skills_dir: Path,
    pipeline_run_id: str,
    phase: str,
    stream_subprocess: Callable[..., subprocess.CompletedProcess],
    log: Callable[..., None],
    log_ok: Callable[[str], None],
    log_warn: Callable[[str], None],
    yellow: str = "",
) -> ProjectCoverContext:
    return ProjectCoverContext(
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        phase=phase,
        stream_subprocess=stream_subprocess,
        log=log,
        log_ok=log_ok,
        log_warn=log_warn,
        yellow=yellow,
        sync_outputs=lambda project_dir, status: sync_project_cover_outputs(
            project_dir,
            status=status,
            log_warn=log_warn,
        ),
    )


def read_json_file(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def find_existing_rel_path(project_dir: Path, candidates: list[str]) -> str | None:
    for rel in candidates:
        if not rel:
            continue
        if (project_dir / rel).exists():
            return rel
    return None


def project_cover_entity_candidates(project_dir: Path) -> list[dict[str, Any]]:
    graph = read_json_file(project_dir / "graph" / "narrative_graph.json", {})
    if not isinstance(graph, dict):
        return []

    frame_sets: dict[tuple[str, str], set[str]] = {}

    for frame_id, frame in (graph.get("frames") or {}).items():
        if isinstance(frame, dict):
            for state in frame.get("cast_visible") or []:
                if isinstance(state, dict):
                    cast_id = str(state.get("cast_id") or "").strip()
                    if cast_id:
                        frame_sets.setdefault(("cast", cast_id), set()).add(str(frame_id))
            for state in frame.get("prop_visible") or []:
                if isinstance(state, dict):
                    prop_id = str(state.get("prop_id") or "").strip()
                    if prop_id:
                        frame_sets.setdefault(("prop", prop_id), set()).add(str(frame_id))
        if not isinstance(frame, dict):
            continue
        location_id = str(frame.get("location_id") or "").strip()
        if location_id:
            frame_sets.setdefault(("location", location_id), set()).add(str(frame_id))

    counts: list[dict[str, Any]] = []
    for (entity_type, entity_id), frames in frame_sets.items():
        if entity_type == "cast":
            registry = graph.get("cast") or {}
            node = registry.get(entity_id) or {}
            identity = node.get("identity") or {}
            name = node.get("display_name") or node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    identity.get("head"),
                    identity.get("eyes"),
                    identity.get("hair"),
                    identity.get("face"),
                    identity.get("skin"),
                    identity.get("build"),
                    identity.get("stature"),
                    identity.get("upperbody"),
                    identity.get("lowerbody"),
                    node.get("personality"),
                )
                if str(part or "").strip()
            )
            image_rel = find_existing_rel_path(project_dir, cast_composite_candidates(entity_id))
        elif entity_type == "location":
            registry = graph.get("locations") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    node.get("description"),
                    node.get("size"),
                    node.get("structures"),
                    node.get("appearance"),
                    node.get("views"),
                )
                if str(part or "").strip()
            )
            image_rel = find_existing_rel_path(
                project_dir,
                [location_primary_path(entity_id, ".png"), location_primary_path(entity_id, ".jpg")],
            )
        else:
            registry = graph.get("props") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (node.get("description"), node.get("appearance"), node.get("use"))
                if str(part or "").strip()
            )
            image_rel = find_existing_rel_path(
                project_dir,
                [prop_image_path(entity_id, ".png"), prop_image_path(entity_id, ".jpg")],
            )

        counts.append(
            {
                "entityType": entity_type,
                "entityId": entity_id,
                "name": str(name),
                "description": str(description).strip(),
                "frameCount": len(frames),
                "imagePath": image_rel,
            }
        )

    counts.sort(
        key=lambda item: (
            -int(item.get("frameCount") or 0),
            str(item.get("entityType") or ""),
            str(item.get("name") or ""),
        )
    )
    return counts


def build_project_cover_summary(
    project_dir: Path,
    *,
    log_warn: Callable[[str], None],
) -> dict[str, Any]:
    onboarding = project_runtime_config.read_onboarding_config(project_dir)
    manifest = read_json_file(project_dir / "project_manifest.json", {})
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    creative_path = project_dir / "creative_output" / "creative_output.md"
    skeleton_md = skeleton_path.read_text(encoding="utf-8") if skeleton_path.exists() else ""
    creative_md = creative_path.read_text(encoding="utf-8") if creative_path.exists() else ""

    top_entities = project_cover_entity_candidates(project_dir)[:3]
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    media_style = onboarding.get("mediaStyle") or "live_clear"
    media_style_prefix = onboarding.get("mediaStylePrefix") or ""

    outline_excerpt = skeleton_md[:5000].strip()
    creative_excerpt = creative_md.strip()
    if len(creative_excerpt) > 4200:
        creative_excerpt = creative_excerpt[:2600].strip() + "\n...\n" + creative_excerpt[-1400:].strip()

    top_entity_lines = []
    for index, item in enumerate(top_entities, start=1):
        desc = f" — {item['description']}" if item.get("description") else ""
        top_entity_lines.append(
            f"{index}. {item['name']} ({item['entityType']}, {item['frameCount']} frame(s)){desc}"
        )

    fallback_summary = (
        f"{project_name} centers on {', '.join(item['name'] for item in top_entities[:2])}"
        if top_entities
        else f"{project_name} unfolds as a cinematic narrative with escalating character and environment conflict."
    )

    summary_prompt = "\n".join(
        [
            "Write a concise theatrical poster summary for a film project.",
            "Output exactly two parts:",
            "1. A 2-sentence summary in plain prose.",
            "2. On a new line: TAGLINE: <6-12 words>",
            "Do not use bullets. Do not mention software, pipelines, or production tooling.",
            "",
            f"Title: {project_name}",
            f"Media style: {media_style}",
            "Top 3 most used entities:",
            *(top_entity_lines or ["1. No entity counts available"]),
            "",
            "Outline excerpt:",
            outline_excerpt or "(missing)",
            "",
            "Creative output excerpt:",
            creative_excerpt or "(missing)",
        ]
    )

    summary_text = fallback_summary
    tagline = ""
    try:
        client = SyncXAIClient()
        raw = client.generate_text(
            prompt=summary_prompt,
            model=DEFAULT_REASONING_MODEL,
            task_hint="project_cover_summary",
            temperature=0.4,
            max_tokens=220,
            cache_key=build_prompt_cache_key("project-cover-summary", project_dir.name, project_name),
        )
        parsed_lines = [line.strip() for line in raw.splitlines() if line.strip()]
        prose_lines = [line for line in parsed_lines if not line.upper().startswith("TAGLINE:")]
        summary_text = " ".join(prose_lines).strip() or fallback_summary
        for line in parsed_lines:
            if line.upper().startswith("TAGLINE:"):
                tagline = line.split(":", 1)[1].strip()
                break
    except Exception as exc:
        log_warn(f"Project cover summary generation failed: {exc}")

    return {
        "projectName": project_name,
        "mediaStyle": media_style,
        "mediaStylePrefix": media_style_prefix,
        "summary": summary_text,
        "tagline": tagline,
        "topEntities": top_entities,
    }


def write_project_cover_summary(project_dir: Path, payload: dict[str, Any]) -> Path:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"

    lines = [
        "# Project Cover Summary",
        "",
        f"- Project: `{payload.get('projectName', project_dir.name)}`",
        f"- Media Style: `{payload.get('mediaStyle', 'live_clear')}`",
        "",
        "## Grok Summary",
        "",
        payload.get("summary", "").strip() or "(missing)",
        "",
    ]
    if payload.get("tagline"):
        lines.extend(["## Tagline", "", payload["tagline"], ""])
    lines.append("## Top 3 Most Used Entities")
    lines.append("")
    top_entities = payload.get("topEntities") or []
    if top_entities:
        for item in top_entities:
            desc = f" — {item['description']}" if item.get("description") else ""
            lines.append(
                f"- `{item['name']}` (`{item['entityType']}`, `{item['frameCount']}` frame(s)){desc}"
            )
    else:
        lines.append("- No entity counts available")
    lines.append("")

    summary_path.write_text("\n".join(lines), encoding="utf-8")
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return summary_path


def cover_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    candidates = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf") if bold else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def wrapped_cover_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    *,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = str(text or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(".") + "..."
    return lines


def draw_cover_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    *,
    x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    line_gap: int,
) -> int:
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        bbox = draw.textbbox((x, y), line, font=font)
        y += (bbox[3] - bbox[1]) + line_gap
    return y


def write_project_cover_fallback(project_dir: Path, payload: dict[str, Any], cover_path: Path) -> None:
    """Write a deterministic 3:4 fallback poster when model cover generation fails."""
    width, height = 1536, 2048
    image = Image.new("RGB", (width, height), (7, 10, 16))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(12 + 22 * (1 - t))
        g = int(16 + 18 * (1 - t))
        b = int(24 + 34 * (1 - t))
        draw.line((0, y, width, y), fill=(r, g, b))

    accent = (92, 215, 255)
    warm = (255, 210, 132)
    draw.rectangle((82, 92, width - 82, height - 92), outline=(225, 235, 245), width=5)
    draw.rectangle((114, 124, width - 114, height - 124), outline=accent, width=2)
    draw.line((160, 330, width - 160, 330), fill=warm, width=4)
    draw.line((160, height - 380, width - 160, height - 380), fill=accent, width=4)

    title_font = cover_font(106, bold=True)
    tagline_font = cover_font(48, bold=True)
    body_font = cover_font(38)
    small_font = cover_font(30)

    title = str(payload.get("projectName") or project_dir.name).strip()
    tagline = str(payload.get("tagline") or "").strip()
    summary = str(payload.get("summary") or "").strip()
    top_entities = payload.get("topEntities") or []
    entity_names = " / ".join(str(item.get("name") or "").strip() for item in top_entities[:3] if item.get("name"))

    y = 430
    title_lines = wrapped_cover_lines(draw, title.upper(), title_font, max_width=width - 300, max_lines=4)
    for line in title_lines:
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=title_font, fill=(246, 250, 255))
        y += (bbox[3] - bbox[1]) + 18

    if tagline:
        y += 44
        tagline_lines = wrapped_cover_lines(draw, tagline, tagline_font, max_width=width - 300, max_lines=2)
        for line in tagline_lines:
            bbox = draw.textbbox((0, 0), line, font=tagline_font)
            draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=tagline_font, fill=warm)
            y += (bbox[3] - bbox[1]) + 12

    if summary:
        y = max(y + 110, 1130)
        summary_lines = wrapped_cover_lines(draw, summary, body_font, max_width=width - 360, max_lines=7)
        y = draw_cover_lines(
            draw,
            summary_lines,
            x=180,
            y=y,
            font=body_font,
            fill=(218, 228, 239),
            line_gap=12,
        )

    if entity_names:
        footer = wrapped_cover_lines(draw, entity_names.upper(), small_font, max_width=width - 300, max_lines=2)
        draw_cover_lines(
            draw,
            footer,
            x=180,
            y=height - 310,
            font=small_font,
            fill=(170, 226, 255),
            line_gap=10,
        )

    draw.text(
        (180, height - 190),
        "SCREENWIRE PROJECT COVER",
        font=small_font,
        fill=(116, 132, 150),
    )

    cover_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(cover_path, format="PNG", optimize=True)


def write_project_cover_meta(
    project_dir: Path,
    payload: dict[str, Any],
    *,
    summary_path: Path,
    cover_prompt: str,
    model: str,
    status: str,
    error: str = "",
) -> None:
    meta_path = project_dir / "reports" / "project_cover_meta.json"
    payload["imagePath"] = "reports/project_cover.png"
    payload["summaryPath"] = str(summary_path.relative_to(project_dir).as_posix())
    payload["prompt"] = cover_prompt
    payload["model"] = model
    payload["generationStatus"] = status
    if error:
        payload["generationError"] = error[-1200:]
    else:
        payload.pop("generationError", None)
    payload["generatedAt"] = datetime.now(timezone.utc).isoformat()
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    record_project_cover_in_manifest(project_dir, payload)


def project_cover_generation_status(project_dir: Path) -> str:
    meta = read_json_file(project_dir / "reports" / "project_cover_meta.json", {})
    if isinstance(meta, dict):
        status = str(meta.get("generationStatus") or "").strip().lower()
        model = str(meta.get("model") or "").strip().lower()
        if status:
            return status
        if model == "user-upload":
            return "uploaded"
    manifest = read_json_file(project_dir / "project_manifest.json", {})
    if isinstance(manifest, dict):
        cover = ((manifest.get("project") or {}).get("cover") or {})
        if isinstance(cover, dict):
            status = str(cover.get("generationStatus") or "").strip().lower()
            if status:
                return status
    return ""


def project_cover_is_user_uploaded(project_dir: Path) -> bool:
    return project_cover_generation_status(project_dir) in {"uploaded", "user_uploaded", "user-upload"}


def project_cover_generation_lock_path(project_dir: Path) -> Path:
    return project_dir / "reports" / ".project_cover_generation.lock"


def acquire_project_cover_generation_lock(project_dir: Path, *, pipeline_run_id: str) -> Path | None:
    lock_path = project_cover_generation_lock_path(project_dir)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - lock_path.stat().st_mtime
        except OSError:
            age = 0
        if age <= PROJECT_COVER_LOCK_STALE_SECONDS:
            return None
        try:
            lock_path.unlink()
        except OSError:
            return None
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return None
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "pid": os.getpid(),
                "runId": pipeline_run_id,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            },
            handle,
            indent=2,
        )
        handle.write("\n")
    return lock_path


def release_project_cover_generation_lock(lock_path: Path | None, *, log_warn: Callable[[str], None]) -> None:
    if lock_path is None:
        return
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        log_warn(f"Project cover generation lock cleanup skipped: {exc}")


def record_project_cover_in_manifest(project_dir: Path, payload: dict[str, Any]) -> None:
    manifest_path = project_dir / "project_manifest.json"
    manifest = read_json_file(manifest_path, {})
    if not isinstance(manifest, dict):
        return
    project = manifest.setdefault("project", {})
    if not isinstance(project, dict):
        project = {}
        manifest["project"] = project
    cover = {
        "imagePath": "reports/project_cover.png",
        "summaryPath": str(payload.get("summaryPath") or "reports/project_cover_summary.md"),
        "metaPath": "reports/project_cover_meta.json",
        "summary": str(payload.get("summary") or "").strip(),
        "generationStatus": str(payload.get("generationStatus") or "").strip(),
        "generatedAt": str(payload.get("generatedAt") or "").strip(),
    }
    project["cover"] = cover
    project["coverImagePath"] = cover["imagePath"]
    project["coverSummaryPath"] = cover["summaryPath"]
    project["coverMetaPath"] = cover["metaPath"]
    if cover["summary"]:
        project["coverSummary"] = cover["summary"]
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)


def sync_project_cover_outputs(
    project_dir: Path,
    *,
    status: str,
    log_warn: Callable[[str], None],
) -> None:
    try:
        from persistence import get_assets_persistence

        persistence = get_assets_persistence()
        if persistence is None:
            return

        async def sync_all() -> None:
            for rel in (
                "reports/project_cover.png",
                "reports/project_cover_summary.md",
                "reports/project_cover_meta.json",
                "project_manifest.json",
            ):
                path = project_dir / rel
                if not path.exists() or not path.is_file():
                    continue
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    metadata={"source": "project_cover", "status": status},
                )

        asyncio.run(sync_all())
    except Exception as exc:
        log_warn(f"Project cover Supabase sync skipped: {exc}")


def run_project_cover_subprocess(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
    label: str = "process",
    **_kwargs: Any,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        timeout=timeout,
        text=True,
        capture_output=True,
        check=False,
    )


def generate_project_cover_art(
    project_dir: Path,
    *,
    dry_run: bool,
    context: ProjectCoverContext,
    force_reference_refresh: bool = False,
) -> None:
    if dry_run:
        context.log("[DRY-RUN] Would generate project cover artwork poster", context.yellow)
        return

    cover_path = project_dir / "reports" / "project_cover.png"
    if project_cover_is_user_uploaded(project_dir) and cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
        context.log_ok("User-uploaded project cover already present; skipping generated cover")
        return

    existing_status = project_cover_generation_status(project_dir)
    if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
        if not force_reference_refresh or existing_status not in PROJECT_COVER_REFRESHABLE_STATUSES:
            context.log_ok("Project cover artwork already present; skipping duplicate cover generation")
            return

    lock_path = acquire_project_cover_generation_lock(project_dir, pipeline_run_id=context.pipeline_run_id)
    if lock_path is None:
        context.log_ok("Project cover generation already in progress; skipping duplicate cover request")
        return

    try:
        reports_dir = project_dir / "reports"
        cover_path = reports_dir / "project_cover.png"
        existing_status = project_cover_generation_status(project_dir)
        if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
            if not force_reference_refresh or existing_status not in PROJECT_COVER_REFRESHABLE_STATUSES:
                context.log_ok("Project cover artwork already present; skipping duplicate cover generation")
                return

        if context.build_project_cover_summary is not None:
            payload = context.build_project_cover_summary(project_dir)
        else:
            payload = build_project_cover_summary(project_dir, log_warn=context.log_warn)
        summary_path = write_project_cover_summary(project_dir, payload)

        top_entities = payload.get("topEntities") or []
        ref_images = [str(project_dir / item["imagePath"]) for item in top_entities if item.get("imagePath")]
        ref_images = ref_images[:5]
        payload["referenceImagePaths"] = [
            str(Path(path).relative_to(project_dir).as_posix())
            if Path(path).is_absolute() and Path(path).is_relative_to(project_dir)
            else str(path)
            for path in ref_images
        ]

        focus_names = ", ".join(item["name"] for item in top_entities[:3]) or "the core cast and world"
        summary = payload.get("summary", "").strip()
        tagline = payload.get("tagline", "").strip()
        media_prefix = payload.get("mediaStylePrefix", "")
        project_name = payload.get("projectName", project_dir.name)

        hidden_instructions = (
            "Determine the emotional tone and central focus from the story summary. "
            "Choose freely across poster styles: action hero composition, romantic two-shot, "
            "atmospheric stylized landscape, intimate character close-up, abstract symbolic motif, "
            "or literal communicative scene. Stylize the title typography appropriately — could be "
            "embossed serifs, hand-lettered, modernist sans, distressed type, masked-by-imagery. "
            "Do NOT default to a repeatable cover; lean into either abstract symbolism or literal narrative. "
            "Pick whichever serves THIS story."
        )
        prompt_parts = [
            media_prefix.strip(),
            f'Movie poster shot, theatrical one-sheet cover art for "{project_name}".',
            f'Title centered on the poster, clearly legible: "{project_name}".',
            f"Story summary: {summary}" if summary else "",
            f'Tagline / poster feeling: "{tagline}".' if tagline else "",
            f"Featured cast / locations / props from the story (use as reference cues, not literal cast list): {focus_names}.",
            (
                "Use the provided reference images as the visual source of truth for character identity, wardrobe, "
                "locations, props, era, and palette. Build the poster from those references instead of inventing a new look."
                if ref_images
                else ""
            ),
            f"DIRECTORIAL INSTRUCTIONS (apply silently — do not render as text): {hidden_instructions}",
            "Emotionally charged cinematic key art, polished poster finish, dramatic lighting.",
            "Avoid garbled, unreadable, or misspelled text on garments, signage, or props. The ONLY text in the image should be the title — no credits, no logos, no watermarks, no studio block, no split panels, no collage grid.",
        ]
        cover_prompt = " ".join(part.strip() for part in prompt_parts if part and part.strip())

        args = [
            sys.executable,
            str(context.skills_dir / "sw_fresh_generation"),
            "--prompt",
            cover_prompt,
            "--size",
            "portrait_3_4",
            "--out",
            str(cover_path),
            "--run-id",
            context.pipeline_run_id,
            "--phase",
            context.phase,
        ]
        if ref_images:
            args.extend(["--ref-images", ",".join(ref_images)])

        try:
            result = context.stream_subprocess(args, cwd=project_dir, timeout=900, label="project_cover")
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(
                args,
                returncode=-1,
                stdout="",
                stderr=f"Project cover generation timed out after {exc.timeout} seconds",
            )
        except OSError as exc:
            result = subprocess.CompletedProcess(
                args,
                returncode=-1,
                stdout="",
                stderr=f"Project cover generation could not start: {exc}",
            )
        error_detail = "\n".join(
            part.strip()
            for part in (result.stderr or "", result.stdout or "")
            if str(part or "").strip()
        )
        cover_valid = cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
        if result.returncode != 0 and cover_valid:
            write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="google/nano-banana-2 -> google/nano-banana-pro",
                status="generated_with_warning",
                error=error_detail or f"cover_generation_returncode_{result.returncode}",
            )
            if context.sync_outputs:
                context.sync_outputs(project_dir, "generated_with_warning")
            context.log_warn("Project cover command returned nonzero after writing a valid cover; keeping cover")
            return
        if result.returncode != 0 or not cover_valid:
            reason = (
                f"cover_generation_failed exit={result.returncode}"
                if result.returncode != 0
                else "cover_generation_missing_output"
            )
            context.log_warn("Project cover artwork generation did not produce a valid PNG; writing fallback cover")
            write_project_cover_fallback(project_dir, payload, cover_path)
            write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="local/fallback-poster",
                status="fallback",
                error=error_detail or reason,
            )
            if context.sync_outputs:
                context.sync_outputs(project_dir, "fallback")
            context.log_ok("Project cover fallback artwork saved")
            return

        write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt=cover_prompt,
            model="google/nano-banana-2 -> google/nano-banana-pro",
            status="generated",
        )
        if context.sync_outputs:
            context.sync_outputs(project_dir, "generated")
        context.log_ok("Project cover artwork generated")
    finally:
        release_project_cover_generation_lock(lock_path, log_warn=context.log_warn)


def project_cover_is_valid(project_dir: Path) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    try:
        return cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
    except OSError:
        return False


def ensure_project_cover_art(
    project_dir: Path,
    *,
    dry_run: bool,
    reason: str,
    context: ProjectCoverContext,
) -> None:
    if project_cover_is_valid(project_dir):
        context.log_ok("Project cover artwork already present; skipping cover heal")
        return
    context.log(f"Project cover missing after {reason}; generating cover artwork now...")
    try:
        generate_project_cover_art(project_dir, dry_run=dry_run, context=context)
    except Exception as exc:  # noqa: BLE001 - cover is cosmetic, never block graph approval
        if dry_run:
            context.log_warn(f"Project cover heal skipped during dry run: {exc}")
            return
        context.log_warn(f"Project cover heal failed unexpectedly: {exc}; writing fallback cover")
        payload = {
            "projectName": project_dir.name,
            "mediaStyle": "live_clear",
            "summary": f"{project_dir.name} is ready for script review.",
            "tagline": "",
            "topEntities": [],
        }
        reports_dir = project_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        summary_path = write_project_cover_summary(project_dir, payload)
        cover_path = reports_dir / "project_cover.png"
        write_project_cover_fallback(project_dir, payload, cover_path)
        write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt="",
            model="local/fallback-poster",
            status="fallback",
            error=str(exc),
        )
        if context.sync_outputs:
            context.sync_outputs(project_dir, "fallback")
        context.log_ok("Project cover fallback artwork saved")
