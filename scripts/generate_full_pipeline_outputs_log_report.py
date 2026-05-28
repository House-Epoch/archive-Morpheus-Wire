#!/usr/bin/env python3
"""Generate a text-only full pipeline outputs log PDF.

The report intentionally embeds no image/video bytes. It lists pipeline
events, API call summaries, subprocess log tails, and media references as text
so beta observability projects can share a compact diagnostic artifact.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from fpdf import FPDF


MEDIA_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".mp4",
    ".mov",
    ".wav",
    ".mp3",
    ".srt",
    ".vtt",
}


def _safe_text(value: Any, *, limit: int = 2000) -> str:
    text = str(value or "")
    text = text.replace("\u2014", "-").replace("\u2013", "-").replace("\u2022", "-")
    text = text.encode("latin-1", "replace").decode("latin-1")
    if len(text) <= limit:
        return text
    return text[:limit] + f"...<truncated {len(text) - limit} chars>"


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_jsonl(path: Path, *, limit: int = 200) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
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


def _collect_local_events(project_dir: Path) -> list[dict[str, Any]]:
    candidates = [
        project_dir / "logs" / "pipeline_events.jsonl",
        project_dir / "logs" / "events.jsonl",
        project_dir / "logs" / "runtime_events.jsonl",
        project_dir / "logs" / "production_coordinator" / "composition_ledger.jsonl",
    ]
    rows: list[dict[str, Any]] = []
    for path in candidates:
        rows.extend(_load_jsonl(path, limit=250))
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
        rel = path.relative_to(project_dir).as_posix()
        tails.append((rel, text[-4000:]))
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
        if ref in seen:
            continue
        seen.add(ref)
        unique.append(ref)
    return unique[:500]


class ReportPdf(FPDF):
    def header(self) -> None:
        self.set_font("Helvetica", "B", 10)
        self.cell(self.epw, 7, "Morpheus Wire - Full Pipeline Outputs Log Report", ln=True)
        self.ln(2)

    def chapter(self, title: str) -> None:
        self.set_font("Helvetica", "B", 12)
        self.cell(self.epw, 8, _safe_text(title, limit=120), ln=True)
        self.set_font("Helvetica", "", 9)

    def body_line(self, text: str = "") -> None:
        self.multi_cell(self.epw, 5, _safe_text(text, limit=2500), wrapmode="CHAR")


def build_report(
    *,
    project_dir: Path,
    output: Path,
    project_id: str,
    job_key: str,
    events_json: Path | None = None,
    api_logs_json: Path | None = None,
    subprocess_log: Path | None = None,
) -> dict[str, Any]:
    output.parent.mkdir(parents=True, exist_ok=True)
    events = _load_json_rows(events_json) or _collect_local_events(project_dir)
    api_logs = _load_json_rows(api_logs_json)
    media_refs = _collect_media_refs(project_dir)
    log_tails = _collect_log_tails(project_dir)
    if subprocess_log and subprocess_log.exists():
        log_tails.insert(0, (subprocess_log.name, subprocess_log.read_text(encoding="utf-8", errors="replace")[-6000:]))

    pdf = ReportPdf()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    pdf.chapter("Report Metadata")
    pdf.body_line(f"Generated at: {datetime.now(timezone.utc).isoformat()}")
    pdf.body_line(f"Project ID: {project_id or project_dir.name}")
    pdf.body_line(f"Job key: {job_key or '-'}")
    pdf.body_line(f"Project directory: {project_dir}")
    pdf.body_line("Scope: text logs, event summaries, API call metadata, and media references only. No image or video bytes are embedded.")
    pdf.ln(2)

    pdf.chapter("Pipeline Event Timeline")
    if events:
        for row in events[-150:]:
            ts = row.get("created_at") or row.get("timestamp") or ""
            event = row.get("event") or row.get("message") or row.get("status") or "event"
            level = row.get("level") or row.get("severity") or ""
            phase = row.get("phase") or row.get("active_phase") or ""
            details = row.get("details") if isinstance(row.get("details"), dict) else {}
            pdf.body_line(f"[{ts}] {level} {phase} {event}")
            if details:
                pdf.body_line(json.dumps(details, ensure_ascii=False, default=str)[:1200])
    else:
        pdf.body_line("No local pipeline event rows were found.")
    pdf.ln(2)

    pdf.chapter("API Call Log")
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
        pdf.body_line("No API call rows were supplied to this local report generator.")
    pdf.ln(2)

    pdf.chapter("Subprocess And Local Log Tails")
    if log_tails:
        for rel, text in log_tails[:20]:
            pdf.body_line(f"--- {rel} ---")
            pdf.body_line(text)
    else:
        pdf.body_line("No local stdout/stderr/log tail files were found.")
    pdf.ln(2)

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
    args = parser.parse_args()

    summary = build_report(
        project_dir=args.project,
        output=args.output,
        project_id=args.project_id,
        job_key=args.job_key,
        events_json=args.events_json,
        api_logs_json=args.api_logs_json,
        subprocess_log=args.subprocess_log,
    )
    print(json.dumps({"status": "ok", **summary}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
