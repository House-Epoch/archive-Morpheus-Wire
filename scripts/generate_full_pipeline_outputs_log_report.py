#!/usr/bin/env python3
"""Generate a comprehensive full-pipeline observability PDF.

The report mechanically intakes EVERYTHING a project produces — stage inputs and
outputs, the narrative graph, per-frame detail, the directional-engine contacts,
every API operation (LLM + replicate calls), inter-stage communications, the
event timeline, log tails, and media references — and renders them on a standard
US-Letter page. It is the single diagnostic artifact for inspecting what each
stage did, what it sent/received, and where per-frame continuity (time-of-day,
camera facing, location view) was engine-resolved vs LLM-authored vs fell back.

Output is text plus a **Frame Outputs Contact Sheet**: a mechanical table that
pairs each project-run frame's generated-output thumbnail with the exact prompt
that produced it and a strip of its input/reference image thumbnails. The
embedded pixels are deliberately LOW resolution (small JPEG thumbnails) so even
a hundreds-of-frames project stays a few-megabyte artifact.

Artifact auto-discovery (each overridable by CLI flag):
  - graph:      <project>/graph/narrative_graph.json
  - prompts:    $MORPHEUSWIRE_PROMPT_TRACE_DIR/prompts.jsonl  (LLM + replicate calls)
  - contacts:   $MORPHEUSWIRE_CONTINUITY_REPORT_DIR/continuity_contacts.jsonl (directional engine)
  - stage I/O:  <project>/source_files/*, <project>/creative_output/*, <project>/logs/**
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# Allow standalone subprocess invocation (the worker runs this directly): ensure
# the repo root is importable so `core.pdf_report` resolves regardless of cwd.
_APP_ROOT = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from core.pdf_report import (
    BODY_FONT,
    CONTACT_MAX_ITEMS,
    StandardReportPDF,
    compose_contact_strip,
    make_thumbnail,
    safe_pdf_text,
)


# Cap a single prompt cell so no contact-sheet row grows taller than a page
# (fpdf2 cannot split one table row across pages). Long prompts are truncated
# with a marker; the full prompt lives in the API/prompt-trace section.
CONTACT_SHEET_PROMPT_LIMIT = 1200

MEDIA_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".mp4", ".mov", ".wav", ".mp3", ".srt", ".vtt",
}


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_jsonl(path: Path | None, *, limit: int = 400) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if path is None or not path.exists():
        return rows
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except Exception:
                payload = {"message": line}
            if isinstance(payload, dict):
                rows.append(payload)
    except Exception:
        return rows
    return rows[-limit:]


def _load_json_rows(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    payload = _load_json(path)
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("events", "logs", "rows", "api_call_logs"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _first_existing(*candidates: Path | None) -> Path | None:
    for candidate in candidates:
        if candidate is not None and candidate.exists():
            return candidate
    return None


def _discover_prompts(project_dir: Path, override: Path | None) -> Path | None:
    env = os.getenv("MORPHEUSWIRE_PROMPT_TRACE_DIR", "").strip()
    return _first_existing(
        override,
        (Path(env) / "prompts.jsonl") if env else None,
        project_dir / "logs" / "prompts.jsonl",
    )


def _discover_contacts(project_dir: Path, override: Path | None) -> Path | None:
    env = os.getenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", "").strip()
    return _first_existing(
        override,
        (Path(env) / "continuity_contacts.jsonl") if env else None,
        project_dir / "logs" / "continuity_contacts.jsonl",
    )


def _collect_local_events(project_dir: Path) -> list[dict[str, Any]]:
    candidates = [
        project_dir / "logs" / "pipeline_events.jsonl",
        project_dir / "logs" / "events.jsonl",
        project_dir / "logs" / "runtime_events.jsonl",
        project_dir / "logs" / "production_coordinator" / "composition_ledger.jsonl",
    ]
    rows: list[dict[str, Any]] = []
    for path in candidates:
        rows.extend(_load_jsonl(path, limit=300))
    rows.sort(key=lambda row: str(row.get("timestamp") or row.get("created_at") or ""))
    return rows[-300:]


def _collect_log_tails(project_dir: Path) -> list[tuple[str, str]]:
    logs_dir = project_dir / "logs"
    if not logs_dir.exists():
        return []
    tails: list[tuple[str, str]] = []
    for path in sorted(logs_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".log", ".txt", ".stderr", ".stdout"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        tails.append((path.relative_to(project_dir).as_posix(), text[-4000:]))
        if len(tails) >= 20:
            break
    return tails


def _manifest_media_refs(value: Any, *, prefix: str = "") -> Iterable[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            next_prefix = f"{prefix}.{key_text}" if prefix else key_text
            if isinstance(item, str) and (
                key_text.lower().endswith(("path", "url", "uri"))
                or item.lower().endswith(tuple(MEDIA_SUFFIXES))
                or item.startswith(("http://", "https://"))
            ):
                yield f"{next_prefix}: {item}"
            else:
                yield from _manifest_media_refs(item, prefix=next_prefix)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _manifest_media_refs(item, prefix=f"{prefix}[{index}]")


def _collect_media_refs(project_dir: Path) -> list[str]:
    refs: list[str] = []
    manifest = _load_json(project_dir / "project_manifest.json")
    if manifest is not None:
        refs.extend(_manifest_media_refs(manifest))
    for path in sorted(project_dir.rglob("*")):
        if len(refs) >= 500:
            break
        if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES:
            try:
                refs.append(path.relative_to(project_dir).as_posix())
            except Exception:
                refs.append(str(path))
    seen: set[str] = set()
    unique: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            unique.append(ref)
    return unique[:500]


def _tod(frame: dict[str, Any]) -> str:
    tod = frame.get("time_of_day")
    if isinstance(tod, dict):
        return str(tod.get("value") or tod.get("label") or "").strip()
    return str(tod or "").strip()


def _frame_rows(graph: dict[str, Any]) -> list[dict[str, Any]]:
    frames = graph.get("frames") or {}
    if isinstance(frames, list):
        frames = {f.get("frame_id", str(i)): f for i, f in enumerate(frames)}
    order = [fid for fid in (graph.get("frame_order") or []) if fid in frames]
    order += [fid for fid in frames if fid not in order]
    rows: list[dict[str, Any]] = []
    for fid in order:
        f = frames.get(fid) or {}
        rows.append(
            {
                "frame_id": fid,
                "scene_id": str(f.get("scene_id") or ""),
                "time_of_day": _tod(f) or "-",
                "camera_facing": str(f.get("camera_facing") or "-"),
                "location_id": str(f.get("location_id") or "-"),
                "scene_intent": "yes" if f.get("scene_intent") else "no",
                "shot": str(f.get("shot_description") or "")[:160],
            }
        )
    return rows


def _resolve_under_project(project_dir: Path, value: Any) -> Path | None:
    """Resolve a manifest/prompt path (project-relative or absolute) to a Path."""
    raw = str(value or "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else project_dir / path


def _frame_run_records(project_dir: Path, graph: dict[str, Any]) -> list[dict[str, Any]]:
    """One record per project-run frame: the exact prompt, its input/reference
    images, and the generated-output image — the inputs the contact sheet pairs.

    Sourced from the saved per-frame image-prompt JSON (``frames/prompts/
    <frame_id>_image.json`` — the actual run record written at generation time).
    Graph ``frame_order`` drives sequence; any frame with a saved prompt or a
    composed output but missing from the graph is still appended so nothing a
    run produced is silently dropped.
    """
    prompts_dir = project_dir / "frames" / "prompts"
    composed_dir = project_dir / "frames" / "composed"

    ordered_ids: list[str] = [r["frame_id"] for r in (_frame_rows(graph) if graph else [])]
    seen = set(ordered_ids)
    discovered: set[str] = set()
    if prompts_dir.is_dir():
        for path in prompts_dir.glob("*_image.json"):
            discovered.add(path.name[: -len("_image.json")])
    if composed_dir.is_dir():
        for path in composed_dir.glob("*_gen.png"):
            discovered.add(path.name[: -len("_gen.png")])
    for fid in sorted(discovered):
        if fid not in seen:
            ordered_ids.append(fid)
            seen.add(fid)

    records: list[dict[str, Any]] = []
    for fid in ordered_ids:
        saved = _load_json(prompts_dir / f"{fid}_image.json") or {}
        refs = saved.get("reference_images") or saved.get("ref_images") or []
        ref_paths = [p for p in (_resolve_under_project(project_dir, r) for r in refs) if p is not None]
        out_path = _resolve_under_project(
            project_dir, saved.get("out_path") or f"frames/composed/{fid}_gen.png"
        )
        records.append(
            {
                "frame_id": fid,
                "prompt": str(saved.get("prompt") or ""),
                "ref_paths": ref_paths,
                "out_path": out_path,
                "has_prompt_record": bool(saved),
            }
        )
    return records


# ── PDF ────────────────────────────────────────────────────────────────────

class ReportPdf(StandardReportPDF):
    """Backwards-compatible alias exposing chapter()/body_line() over the
    StandardReportPDF base (which guarantees standard-page wrapping)."""

    def chapter(self, title: str) -> None:
        self.ln(1)
        self.heading(title)

    def body_line(self, text: str = "") -> None:
        self.body(text)


def _render_frame_contact_sheet(pdf: ReportPdf, records: list[dict[str, Any]]) -> dict[str, int]:
    """Render the mechanical Frame | Output | Prompt | Input-refs table.

    Each row pairs a project-run frame's generated-output thumbnail with the
    exact prompt that produced it and a composited strip of its input/reference
    image thumbnails. Returns render counts for the report summary.
    """
    counts = {"rendered": 0, "with_output": 0, "with_inputs": 0}
    # Proportions scaled to the content width by fpdf2: Frame / Output (image) /
    # Prompt (text) / Input refs (image strip).
    pdf.set_font(BODY_FONT, "", 7)
    with pdf.table(
        col_widths=(13, 25, 32, 30),
        text_align=("LEFT", "CENTER", "LEFT", "CENTER"),
        v_align="TOP",
        line_height=4,
        padding=1.5,
    ) as table:
        header = table.row()
        for label in ("Frame", "Output", "Prompt", "Input refs"):
            header.cell(label)
        for record in records:
            out_thumb = make_thumbnail(record["out_path"]) if record["out_path"] else None
            strip, included, total = compose_contact_strip(
                record["ref_paths"], max_items=CONTACT_MAX_ITEMS
            )
            note = f"inputs: {total}" + (f" (showing {included})" if total > included else "")
            row = table.row()
            row.cell(safe_pdf_text(f"{record['frame_id']}\n{note}", limit=80))
            if out_thumb is not None:
                row.cell(img=out_thumb, img_fill_width=True)
                counts["with_output"] += 1
            else:
                row.cell("(no output image)")
            row.cell(safe_pdf_text(record["prompt"] or "(no saved prompt)", limit=CONTACT_SHEET_PROMPT_LIMIT))
            if strip is not None:
                row.cell(img=strip, img_fill_width=True)
                counts["with_inputs"] += 1
            else:
                row.cell("(none)")
            counts["rendered"] += 1
    return counts


def build_report(
    *,
    project_dir: Path,
    output: Path,
    project_id: str,
    job_key: str,
    events_json: Path | None = None,
    api_logs_json: Path | None = None,
    subprocess_log: Path | None = None,
    prompts_jsonl: Path | None = None,
    continuity_jsonl: Path | None = None,
) -> dict[str, Any]:
    output.parent.mkdir(parents=True, exist_ok=True)

    events = _load_json_rows(events_json) or _collect_local_events(project_dir)
    api_logs = _load_json_rows(api_logs_json)
    media_refs = _collect_media_refs(project_dir)
    log_tails = _collect_log_tails(project_dir)
    if subprocess_log and subprocess_log.exists():
        log_tails.insert(0, (subprocess_log.name, subprocess_log.read_text(encoding="utf-8", errors="replace")[-6000:]))

    graph = _load_json(project_dir / "graph" / "narrative_graph.json") or {}
    frame_rows = _frame_rows(graph) if graph else []
    frame_records = _frame_run_records(project_dir, graph)
    prompt_calls = _load_jsonl(_discover_prompts(project_dir, prompts_jsonl), limit=400)
    contacts = _load_jsonl(_discover_contacts(project_dir, continuity_jsonl), limit=1000)

    onboarding = _load_json(project_dir / "source_files" / "onboarding_config.json") or {}
    room_intent = _load_json(project_dir / "creative_output" / "room_intent.json") or {}

    pdf = ReportPdf(title="Morpheus Wire - Full Pipeline Outputs Log Report")
    pdf.add_page()

    # 1) Metadata
    pdf.chapter("Report Metadata")
    pdf.body_line(f"Generated at: {datetime.now(timezone.utc).isoformat()}")
    pdf.body_line(f"Project ID: {project_id or project_dir.name}")
    pdf.body_line(f"Job key: {job_key or '-'}")
    pdf.body_line(f"Project directory: {project_dir}")
    pdf.body_line(
        "Scope: stage inputs/outputs, narrative graph, per-frame detail, a frame-outputs "
        "contact sheet (generated thumbnail + prompt + input image thumbnails), "
        "directional-engine contacts, API operations, communications, events, log tails, "
        "and media references."
    )

    # 2) Stage Inputs (Stage 0/1)
    pdf.chapter("Stage Inputs (onboarding + source)")
    if onboarding:
        for key in ("projectName", "creativeFreedom", "frameBudget", "mediaStyle"):
            if key in onboarding:
                pdf.body_line(f"{key}: {onboarding.get(key)}")
        pitch = project_dir / "source_files" / "pitch.md"
        if pitch.exists():
            pdf.body_line("--- source_files/pitch.md (head) ---")
            pdf.body_line(pitch.read_text(encoding="utf-8", errors="replace")[:1200])
    else:
        pdf.body_line("No onboarding_config.json found.")

    # 3) Stage Outputs — authoring (Stage 1-2)
    pdf.chapter("Stage Outputs (authoring: manifest / room-intent / dialogue)")
    manifest_md = project_dir / "creative_output" / "manifest.md"
    if manifest_md.exists():
        text = manifest_md.read_text(encoding="utf-8", errors="replace")
        pdf.body_line(f"creative_output/manifest.md: {len(text)} chars")
        pdf.body_line(text[:1500])
    if room_intent:
        pdf.body_line(f"room_intent.json: {len(room_intent)} location floorplan(s): {', '.join(list(room_intent)[:8])}")
    dialogue = _load_json(project_dir / "dialogue.json")
    if isinstance(dialogue, list):
        pdf.body_line(f"dialogue.json: {len(dialogue)} line(s)")

    # 4) Graph data (Stage 3)
    pdf.chapter("Narrative Graph (Stage 3)")
    if graph:
        for kind in ("cast", "locations", "sublocations", "props", "beats", "frames", "edges"):
            val = graph.get(kind)
            n = len(val) if isinstance(val, (list, dict)) else 0
            pdf.body_line(f"{kind}: {n}")
    else:
        pdf.body_line("No graph/narrative_graph.json found.")

    # 5) Per-frame detail — the continuity-drift surface
    pdf.chapter("Per-Frame Detail (time-of-day / camera / location / scene-intent)")
    if frame_rows:
        # Flag intra-scene drift so the reader sees it immediately.
        by_scene: dict[str, set[str]] = defaultdict(set)
        for r in frame_rows:
            by_scene[r["scene_id"]].add(r["time_of_day"])
        drift_scenes = {s for s, tods in by_scene.items() if len(tods) > 1}
        if drift_scenes:
            pdf.body_line(f"** time-of-day DRIFT within scene(s): {', '.join(sorted(drift_scenes))} **")
        for r in frame_rows:
            flag = "  <-- TOD-DRIFT" if r["scene_id"] in drift_scenes else ""
            pdf.body_line(
                f"{r['frame_id']} | scene={r['scene_id']} | tod={r['time_of_day']} | "
                f"cam={r['camera_facing']} | loc={r['location_id']} | scene_intent={r['scene_intent']}{flag}"
            )
            if r["shot"]:
                pdf.body_line(f"    shot: {r['shot']}")
    else:
        pdf.body_line("No frames in graph.")

    # 5b) Frame outputs contact sheet — generated thumbnail + prompt + input
    # image thumbnails, mechanically tabled. Guarded: any rendering error
    # degrades to a note rather than aborting the whole report.
    pdf.chapter("Frame Outputs Contact Sheet (output thumbnail / prompt / input refs)")
    contact_sheet_counts = {"rendered": 0, "with_output": 0, "with_inputs": 0}
    renderable = [r for r in frame_records if r["out_path"] or r["ref_paths"] or r["prompt"]]
    if renderable:
        pdf.body_line(
            f"{len(renderable)} project-run frame(s). Thumbnails are low-resolution; "
            "the exact full prompt for each frame is also in the API/prompt-trace section."
        )
        try:
            contact_sheet_counts = _render_frame_contact_sheet(pdf, renderable)
        except Exception as exc:  # noqa: bare-except-ok — never break the report
            pdf.body_line(f"Contact sheet rendering skipped: {type(exc).__name__}: {exc}")
    else:
        pdf.body_line(
            "No per-frame run records found (no frames/prompts/*_image.json or "
            "frames/composed/*_gen.png)."
        )

    # 6) Directional engine + continuity contacts (engine vs llm vs fallback)
    pdf.chapter("Directional Engine + Continuity Contacts")
    if contacts:
        by_cp: Counter = Counter()
        by_cp_src: Counter = Counter()
        for c in contacts:
            cp = str(c.get("contact_point") or c.get("checkpoint") or "?")
            src = str(c.get("source") or "?")
            by_cp[cp] += 1
            by_cp_src[(cp, src)] += 1
        pdf.body_line("Contact-point source distribution (engine=deterministic, llm=drift-prone, fallback=silent-degrade):")
        for cp in sorted(by_cp):
            srcs = ", ".join(f"{s}={n}" for (c2, s), n in sorted(by_cp_src.items()) if c2 == cp)
            pdf.body_line(f"  {cp}: total={by_cp[cp]}  [{srcs}]")
        # Surface the actual per-frame camera-facing / directional contacts (the drift evidence).
        facing = [c for c in contacts if str(c.get("contact_point")) in ("camera_facing", "directional_solve", "cardinal_location_ref")]
        if facing:
            pdf.body_line("Per-frame directional contacts (most recent 80):")
            for c in facing[-80:]:
                pdf.body_line(
                    f"  [{c.get('contact_point')}] frame={c.get('frame_id','-')} src={c.get('source','-')} "
                    f"facing={c.get('camera_facing','-')} loc={c.get('location_id','-')}"
                )
    else:
        pdf.body_line(
            "No continuity_contacts.jsonl found. Run with MORPHEUSWIRE_CONTINUITY_REPORT_DIR set "
            "(or pass --continuity-jsonl) to capture directional-engine contacts."
        )

    # 7) API operations — LLM + replicate prompt trace
    pdf.chapter("API Operations (LLM + media prompt trace)")
    if prompt_calls:
        kinds = Counter(str(c.get("kind") or "?") for c in prompt_calls)
        pdf.body_line("Call counts by kind: " + ", ".join(f"{k}={n}" for k, n in kinds.items()))
        for c in prompt_calls[-120:]:
            ts = c.get("ts")
            ts = (str(ts)[:19] if not isinstance(ts, str) else ts[:19]) if ts else "-"
            err = c.get("error")
            resp = c.get("response_text") or c.get("response") or ""
            pdf.body_line(
                f"[{ts}] {c.get('kind','?')} caller={c.get('caller','-')} model={c.get('model','-')} "
                f"resp_len={len(str(resp))}{' ERROR' if err else ''}"
            )
            if err:
                pdf.body_line(f"    error: {err}")
    else:
        pdf.body_line(
            "No prompts.jsonl found. Run with MORPHEUSWIRE_PROMPT_TRACE_DIR set (or pass "
            "--prompts-jsonl) to capture every LLM/replicate call."
        )

    # 8) API call log (full-pipeline observability table rows, if supplied)
    pdf.chapter("API Call Log (provider/latency)")
    if api_logs:
        for row in api_logs[-150:]:
            pdf.body_line(
                "[{created}] {provider}.{api} {method} {endpoint} status={status} "
                "success={success} latency_ms={latency}".format(
                    created=row.get("created_at") or "",
                    provider=row.get("provider") or "",
                    api=row.get("api_name") or "",
                    method=row.get("method") or "",
                    endpoint=row.get("endpoint") or "",
                    status=row.get("status_code") or "",
                    success=row.get("success"),
                    latency=row.get("latency_ms") or "",
                )
            )
            if row.get("error_message"):
                pdf.body_line(f"Error: {row.get('error_type')}: {row.get('error_message')}")
    else:
        pdf.body_line("No API call rows were supplied (pass --api-logs-json or enable MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY).")

    # 9) Event timeline
    pdf.chapter("Pipeline Event Timeline")
    if events:
        for row in events[-150:]:
            ts = row.get("created_at") or row.get("timestamp") or ""
            event = row.get("event") or row.get("message") or row.get("status") or "event"
            level = row.get("level") or row.get("severity") or ""
            phase = row.get("phase") or row.get("active_phase") or ""
            pdf.body_line(f"[{ts}] {level} {phase} {event}")
            details = row.get("details") if isinstance(row.get("details"), dict) else {}
            if details:
                pdf.body_line(json.dumps(details, ensure_ascii=False, default=str)[:1000])
    else:
        pdf.body_line("No local pipeline event rows were found.")

    # 10) Log tails
    pdf.chapter("Subprocess And Local Log Tails")
    if log_tails:
        for rel, text in log_tails[:20]:
            pdf.body_line(f"--- {rel} ---")
            pdf.body_line(text)
    else:
        pdf.body_line("No local stdout/stderr/log tail files were found.")

    # 11) Media references
    pdf.chapter("Media References")
    if media_refs:
        for ref in media_refs[:500]:
            pdf.body_line(ref)
    else:
        pdf.body_line("No media references were discovered.")

    pdf.output(str(output))
    return {
        "event_count": len(events),
        "api_call_count": len(api_logs),
        "media_reference_count": len(media_refs),
        "log_tail_count": len(log_tails),
        "frame_count": len(frame_rows),
        "directional_contact_count": len(contacts),
        "prompt_call_count": len(prompt_calls),
        "frame_contact_sheet_count": contact_sheet_counts["rendered"],
        "frame_contact_sheet_with_output": contact_sheet_counts["with_output"],
        "frame_contact_sheet_with_inputs": contact_sheet_counts["with_inputs"],
        "output": str(output),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--project-id", default="")
    parser.add_argument("--job-key", default="")
    parser.add_argument("--events-json", type=Path)
    parser.add_argument("--api-logs-json", type=Path)
    parser.add_argument("--subprocess-log", type=Path)
    parser.add_argument("--prompts-jsonl", type=Path)
    parser.add_argument("--continuity-jsonl", type=Path)
    args = parser.parse_args()

    summary = build_report(
        project_dir=args.project,
        output=args.output,
        project_id=args.project_id,
        job_key=args.job_key,
        events_json=args.events_json,
        api_logs_json=args.api_logs_json,
        subprocess_log=args.subprocess_log,
        prompts_jsonl=args.prompts_jsonl,
        continuity_jsonl=args.continuity_jsonl,
    )
    print(json.dumps({"status": "ok", **summary}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
