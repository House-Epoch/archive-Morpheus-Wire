#!/usr/bin/env python3
"""Generate a comprehensive, text-only full-pipeline observability PDF.

The report mechanically intakes EVERYTHING a project produces — stage inputs and
outputs, the narrative graph, per-frame detail, the directional-engine contacts,
every API operation (LLM + replicate calls), inter-stage communications, the
event timeline, log tails, and media references — and renders them as text on a
standard US-Letter page (no image/video bytes embedded). It is the single
diagnostic artifact for inspecting what each stage did, what it sent/received,
and where per-frame continuity (time-of-day, camera facing, location view) was
engine-resolved vs LLM-authored vs fell back.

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
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Allow standalone subprocess invocation (the worker runs this directly): ensure
# the repo root is importable so `core.pdf_report` resolves regardless of cwd.
_APP_ROOT = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from core.pdf_report import StandardReportPDF, safe_pdf_text
from observability.pipeline_intake import collect_observability


# ── PDF ────────────────────────────────────────────────────────────────────

class ReportPdf(StandardReportPDF):
    """Backwards-compatible alias exposing chapter()/body_line() over the
    StandardReportPDF base (which guarantees standard-page wrapping)."""

    def chapter(self, title: str) -> None:
        self.ln(1)
        self.heading(title)

    def body_line(self, text: str = "") -> None:
        self.body(text)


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

    # UNIFIED: both this text report and the rich HTML Test_report draw from the
    # one canonical intake (observability.pipeline_intake.collect_observability),
    # so they can never diverge or develop coverage gaps. This module is now a
    # pure text RENDERER over that structured observability.
    obs = collect_observability(
        project_dir=project_dir,
        project_id=project_id,
        job_key=job_key,
        events_json=events_json,
        api_logs_json=api_logs_json,
        subprocess_log=subprocess_log,
        prompts_jsonl=prompts_jsonl,
        continuity_jsonl=continuity_jsonl,
        prompt_limit=400,
        contact_limit=1000,
        media_limit=500,
    )
    events = obs.events
    api_logs = obs.api_logs
    media_refs = obs.media_refs
    log_tails = obs.log_tails
    graph = obs.graph
    frame_rows = obs.frames          # list[FrameView]
    prompt_calls = obs.prompt_calls
    contacts = obs.contacts
    onboarding = obs.onboarding
    room_intent = obs.room_intent

    pdf = ReportPdf(title="Morpheus Wire - Full Pipeline Outputs Log Report")
    pdf.add_page()

    # 1) Metadata
    pdf.chapter("Report Metadata")
    pdf.body_line(f"Generated at: {datetime.now(timezone.utc).isoformat()}")
    pdf.body_line(f"Project ID: {project_id or project_dir.name}")
    pdf.body_line(f"Job key: {job_key or '-'}")
    pdf.body_line(f"Project directory: {project_dir}")
    pdf.body_line(
        "Scope: stage inputs/outputs, narrative graph, per-frame detail, directional-engine "
        "contacts, API operations, communications, events, log tails, and media references "
        "(text only — no image/video bytes)."
    )

    # 2) Stage Inputs (Stage 0/1)
    pdf.chapter("Stage Inputs (onboarding + source)")
    if onboarding:
        for key in ("projectName", "creativeFreedom", "frameBudget", "mediaStyle"):
            if key in onboarding:
                pdf.body_line(f"{key}: {onboarding.get(key)}")
        if obs.pitch:
            pdf.body_line("--- source_files/pitch.md (head) ---")
            pdf.body_line(obs.pitch[:1200])
    else:
        pdf.body_line("No onboarding_config.json found.")

    # 3) Stage Outputs — authoring (Stage 1-2)
    pdf.chapter("Stage Outputs (authoring: manifest / room-intent / dialogue)")
    if obs.manifest_md:
        pdf.body_line(f"creative_output/manifest.md: {len(obs.manifest_md)} chars")
        pdf.body_line(obs.manifest_md[:1500])
    if room_intent:
        pdf.body_line(f"room_intent.json: {len(room_intent)} location floorplan(s): {', '.join(list(room_intent)[:8])}")
    if obs.dialogue:
        pdf.body_line(f"dialogue.json: {len(obs.dialogue)} line(s)")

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
        # Flag intra-scene drift so the reader sees it immediately (shared
        # property on the intake — same drift signal the HTML Test_report uses).
        drift_scenes = set(obs.tod_drift_scenes)
        if drift_scenes:
            pdf.body_line(f"** time-of-day DRIFT within scene(s): {', '.join(sorted(drift_scenes))} **")
        for fr in frame_rows:
            flag = "  <-- TOD-DRIFT" if fr.scene_id in drift_scenes else ""
            scene_intent = "yes" if fr.scene_intent else "no"
            pdf.body_line(
                f"{fr.frame_id} | scene={fr.scene_id} | tod={fr.time_of_day} | "
                f"cam={fr.camera_facing} | loc={fr.location_id} | scene_intent={scene_intent}{flag}"
            )
            if fr.shot_description:
                pdf.body_line(f"    shot: {fr.shot_description[:160]}")
    else:
        pdf.body_line("No frames in graph.")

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
            # The jsonl accumulates across job runs and some call sites log the
            # same contact more than once — collapse identical (cp, frame, src,
            # payload) rows, keeping the LATEST, so the report reads one line
            # per distinct contact instead of a wall of duplicates.
            deduped: dict[str, dict] = {}
            for c in facing:
                key = json.dumps(
                    [c.get("contact_point"), c.get("frame_id"), c.get("source"), c.get("payload")],
                    sort_keys=True, default=str,
                )
                deduped[key] = c
            unique = list(deduped.values())
            dropped = len(facing) - len(unique)
            pdf.body_line(
                f"Per-frame directional contacts (most recent 80 of {len(unique)} distinct"
                + (f"; {dropped} duplicate rows collapsed" if dropped else "") + "):"
            )
            for c in unique[-80:]:
                # Detail fields live under the record's ``payload`` (see
                # observability/continuity_report.py record_contact). Key names
                # vary by contact point: cardinal_location_ref carries
                # ``facing``/``location_id``/``note``; camera_facing carries
                # ``resolved``/``cam_direction_hint``.
                p = c.get("payload") if isinstance(c.get("payload"), dict) else {}
                facing_val = p.get("facing") or p.get("resolved") or p.get("camera_facing") or "-"
                loc_val = p.get("location_id") or c.get("location_id") or "-"
                extras = ", ".join(
                    f"{k}={p[k]}"
                    for k in ("facing_source", "selected", "note", "variant_path", "reason", "cam_direction_hint")
                    if p.get(k) not in (None, "")
                )
                pdf.body_line(
                    f"  [{c.get('contact_point')}] frame={c.get('frame_id','-')} src={c.get('source','-')} "
                    f"facing={facing_val} loc={loc_val}{('  ' + extras) if extras else ''}"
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
