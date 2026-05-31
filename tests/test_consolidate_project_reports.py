from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from core.pdf_report import StandardReportPDF
from scripts.consolidate_project_reports import (
    build_consolidated_report,
    discover_report_pdfs,
)


def _make_pdf(path: Path, pages: int, title: str) -> None:
    pdf = StandardReportPDF(title=title)
    for index in range(pages):
        pdf.add_page()
        pdf.heading(f"{title} page {index + 1}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(pdf.output()))


def test_discovery_orders_progress_then_operations_and_excludes_bundles(tmp_path) -> None:
    reports = tmp_path / "project" / "reports"
    _make_pdf(reports / "full_pipeline_outputs_log_phase_5_T.pdf", 3, "Ops")
    _make_pdf(reports / "phase_translation_audit_phase_5_T.pdf", 2, "Audit")
    _make_pdf(reports / "consolidated_report_phase_4_T.pdf", 1, "Old bundle")
    _make_pdf(reports / "archive" / "phase_translation_audit_phase_4.pdf", 9, "Archived")

    discovered = discover_report_pdfs(reports, exclude=set())
    names = [p.name for p in discovered]
    # Progress (phase_translation_audit) sorts before operations (full_pipeline);
    # the prior consolidated bundle and the archive/ subtree are excluded.
    assert names == [
        "phase_translation_audit_phase_5_T.pdf",
        "full_pipeline_outputs_log_phase_5_T.pdf",
    ]


def test_build_consolidated_report_merges_with_cover_and_bookmarks(tmp_path) -> None:
    project_dir = tmp_path / "project"
    reports = project_dir / "reports"
    _make_pdf(reports / "phase_translation_audit_phase_5_T.pdf", 2, "Audit")
    _make_pdf(reports / "full_pipeline_outputs_log_phase_5_T.pdf", 3, "Ops")

    output = reports / "consolidated_report_phase_5_NEW.pdf"
    summary = build_consolidated_report(
        project_dir=project_dir, output=output, project_id="demo", job_key="phase_5"
    )

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF")
    assert summary["source_count"] == 2
    # cover (1) + audit (2) + ops (3)
    assert summary["total_pages"] == 6
    assert [item["kind"] for item in summary["included"]] == [
        "phase_translation_audit",
        "full_pipeline_outputs_log",
    ]
    reader = PdfReader(str(output))
    titles = [item.title for item in reader.outline if hasattr(item, "title")]
    assert titles[0] == "Cover & Contents"
    assert len(titles) == 3  # cover + one bookmark per source


def test_explicit_inputs_are_used_in_order_and_corrupt_skipped(tmp_path) -> None:
    project_dir = tmp_path / "project"
    reports = project_dir / "reports"
    _make_pdf(reports / "a.pdf", 1, "A")
    _make_pdf(reports / "b.pdf", 2, "B")
    corrupt = reports / "c.pdf"
    corrupt.write_bytes(b"%PDF-1.4 not really a pdf")

    output = reports / "consolidated_report.pdf"
    summary = build_consolidated_report(
        project_dir=project_dir,
        output=output,
        inputs=[reports / "b.pdf", reports / "a.pdf", corrupt],
    )

    assert summary["source_count"] == 2
    assert summary["skipped_count"] == 1
    assert [item["name"] for item in summary["included"]] == ["b.pdf", "a.pdf"]
    # cover (1) + b (2) + a (1)
    assert summary["total_pages"] == 4


def test_zero_sources_writes_cover_only_and_does_not_raise(tmp_path) -> None:
    project_dir = tmp_path / "project"
    (project_dir / "reports").mkdir(parents=True)
    output = project_dir / "reports" / "consolidated_report.pdf"

    summary = build_consolidated_report(project_dir=project_dir, output=output)

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF")
    assert summary["source_count"] == 0
    assert summary["total_pages"] == 1
