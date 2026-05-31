#!/usr/bin/env python3
"""Consolidate a project's per-run report PDFs into ONE navigable bundle.

Each completed pipeline job already produces separate PDFs under
``<project>/reports/`` — the Phase Translation Audit (pipeline *progress*) and
the Full Pipeline Outputs Log (*operations* + the frame-outputs contact sheet).
This script merges whatever report PDFs a project has collected into a single
US-Letter document with a generated cover/contents page and one PDF
outline bookmark per source report, so an operator opens one file instead of
hunting through many.

Sources are either passed explicitly (``--inputs a.pdf b.pdf``) or
auto-discovered in ``<project>/reports/`` (top level only; the ``archive/``
subtree and any prior consolidated bundle are excluded so re-runs never nest).
Merging uses pypdf (already a project dependency); the cover is built on the
shared ``StandardReportPDF`` standard so the bundle opens on the same page size
as the reports it wraps.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Standalone subprocess invocation (the worker runs this directly): ensure the
# repo root is importable so ``core.pdf_report`` resolves regardless of cwd.
_APP_ROOT = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from pypdf import PdfReader, PdfWriter

from core.pdf_report import StandardReportPDF

# Known report kinds → (sort priority, human label). Lower priority sorts first
# so the bundle reads progress-then-operations; unknown kinds fall to the end
# in filename order. Detection is by filename prefix (how the worker names them).
_KIND_ORDER: dict[str, tuple[int, str]] = {
    "phase_translation_audit": (0, "Phase Translation Audit - pipeline progress"),
    "full_pipeline_outputs_log": (1, "Full Pipeline Outputs Log - operations & frame outputs"),
    "phase_boundary_validation": (2, "Phase Boundary Validation"),
    "operational_risk_audit": (3, "Operational Risk Audit"),
}
_DEFAULT_KIND = (5, "Report")
# Filename markers that identify an already-consolidated bundle (excluded from
# discovery so consolidating twice never nests bundles inside bundles).
_BUNDLE_MARKERS = ("consolidated", "_bundle", "project_report_bundle")


def _kind_for(path: Path) -> str:
    name = path.name.lower()
    for kind in _KIND_ORDER:
        if name.startswith(kind):
            return kind
    if "phase_boundary" in name or "_validation_" in name:
        return "phase_boundary_validation"
    return "report"


def _sort_key(path: Path) -> tuple[int, str]:
    priority = _KIND_ORDER.get(_kind_for(path), _DEFAULT_KIND)[0]
    return (priority, path.name.lower())


def _is_bundle(path: Path) -> bool:
    name = path.name.lower()
    return any(marker in name for marker in _BUNDLE_MARKERS)


def discover_report_pdfs(reports_dir: Path, *, exclude: set[Path]) -> list[Path]:
    """Top-level report PDFs in `reports_dir`, excluding archives, prior
    bundles, and any path in `exclude`, sorted progress-then-operations."""
    if not reports_dir.is_dir():
        return []
    found: list[Path] = []
    for path in reports_dir.glob("*.pdf"):
        if not path.is_file() or path.resolve() in exclude or _is_bundle(path):
            continue
        found.append(path)
    return sorted(found, key=_sort_key)


def _read_pdf(path: Path) -> PdfReader | None:
    """Return a PdfReader for `path`, or None when it is missing / empty /
    unreadable (a single bad report never aborts the whole bundle)."""
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:  # noqa: bare-except-ok — undecryptable report is skipped
                return None
        # Touch the page tree so a truncated/corrupt file fails here, not mid-merge.
        if len(reader.pages) == 0:
            return None
        return reader
    except Exception:  # noqa: bare-except-ok — a bad report must not abort the bundle
        return None


def _build_cover(
    *,
    project_id: str,
    job_key: str,
    sources: list[dict[str, Any]],
    skipped: list[dict[str, str]],
) -> bytes:
    """Render the consolidated bundle's cover + contents page as PDF bytes."""
    pdf = StandardReportPDF(title="Morpheus Wire - Consolidated Project Report")
    pdf.add_page()
    pdf.heading("Consolidated Project Report")
    pdf.body(f"Generated at: {datetime.now(timezone.utc).isoformat()}")
    pdf.body(f"Project ID: {project_id or '-'}")
    pdf.body(f"Job key: {job_key or '-'}")
    pdf.body(
        f"Bundled reports: {len(sources)}"
        f"  (total content pages: {sum(s['pages'] for s in sources)})"
    )
    pdf.ln(2)
    pdf.heading("Contents", size=11)
    if sources:
        for index, source in enumerate(sources, start=1):
            pdf.body(
                f"{index}. {source['label']}"
                f"  -  {source['pages']} page(s)  -  {source['name']}"
            )
    else:
        pdf.body("No source report PDFs were found to consolidate.")
    if skipped:
        pdf.ln(2)
        pdf.heading("Skipped (unreadable / empty)", size=11)
        for item in skipped:
            pdf.body(f"- {item['name']}: {item['reason']}")
    return bytes(pdf.output())


def build_consolidated_report(
    *,
    project_dir: Path,
    output: Path,
    project_id: str = "",
    job_key: str = "",
    inputs: list[Path] | None = None,
) -> dict[str, Any]:
    """Merge the project's report PDFs into a single bundle at `output`.

    When `inputs` is given those exact PDFs are used (in order); otherwise the
    reports directory is auto-discovered. Always writes a cover page, so the
    output exists even when zero sources resolve (``source_count == 0``).
    Returns a summary suitable for the worker's findings_summary.
    """
    project_dir = project_dir.resolve()
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    if inputs:
        candidates = [p if p.is_absolute() else (project_dir / p) for p in inputs]
    else:
        candidates = discover_report_pdfs(project_dir / "reports", exclude={output})

    sources: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for path in candidates:
        reader = _read_pdf(path)
        if reader is None:
            skipped.append({"name": path.name, "reason": "missing/empty/unreadable"})
            continue
        kind = _kind_for(path)
        sources.append(
            {
                "path": path,
                "name": path.name,
                "kind": kind,
                "label": _KIND_ORDER.get(kind, _DEFAULT_KIND)[1],
                "reader": reader,
                "pages": len(reader.pages),
            }
        )

    writer = PdfWriter()
    cover_bytes = _build_cover(
        project_id=project_id, job_key=job_key, sources=sources, skipped=skipped
    )
    writer.append(PdfReader(io.BytesIO(cover_bytes)))
    writer.add_outline_item("Cover & Contents", 0)
    for source in sources:
        start_page = len(writer.pages)
        writer.append(source["reader"])
        writer.add_outline_item(source["label"], start_page)

    with output.open("wb") as handle:
        writer.write(handle)

    return {
        "output": str(output),
        "source_count": len(sources),
        "skipped_count": len(skipped),
        "total_pages": len(writer.pages),
        "included": [
            {"name": s["name"], "kind": s["kind"], "pages": s["pages"]} for s in sources
        ],
        "skipped": skipped,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Consolidate a project's report PDFs into one bundle.")
    parser.add_argument("--project", "--project-dir", dest="project", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--project-id", default="")
    parser.add_argument("--job-key", default="")
    parser.add_argument(
        "--inputs",
        nargs="*",
        type=Path,
        default=None,
        help="Explicit source PDFs (in order). Omit to auto-discover <project>/reports/*.pdf.",
    )
    args = parser.parse_args()

    summary = build_consolidated_report(
        project_dir=args.project,
        output=args.output,
        project_id=args.project_id,
        job_key=args.job_key,
        inputs=args.inputs,
    )
    print(json.dumps({"status": "ok", **summary}, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
