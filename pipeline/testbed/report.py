"""US-Letter PDF renderer for terminal testbed evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from fpdf.fonts import FontFace

from core.pdf_report import StandardReportPDF, safe_pdf_text


class TestbedPDF(StandardReportPDF):
    def section(self, title: str) -> None:
        self.ln(2)
        self.heading(title, size=12)

    def note(self, text: str) -> None:
        self.body(text, size=8, height=4.3)


def _table(
    pdf: TestbedPDF,
    headings: tuple[str, ...],
    rows: Iterable[Iterable[Any]],
    *,
    widths: tuple[float, ...],
) -> None:
    materialized = [
        tuple(safe_pdf_text("" if value is None else str(value), limit=1200) for value in row)
        for row in rows
    ]
    if not materialized:
        pdf.note("No records.")
        return
    style = FontFace(emphasis="B", fill_color=(225, 232, 240))
    with pdf.table(
        borders_layout="HORIZONTAL_LINES",
        col_widths=widths,
        first_row_as_headings=True,
        headings_style=style,
        line_height=4.5,
        repeat_headings=1,
        text_align="LEFT",
        width=pdf.epw,
    ) as table:
        header = table.row()
        for heading in headings:
            header.cell(heading)
        for values in materialized:
            row = table.row()
            for value in values:
                row.cell(value)


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def generate_pdf(run_manifest: Path, output: Path) -> dict[str, Any]:
    """Render one completed or failed terminal invocation to a local PDF."""

    run = _read_json(run_manifest)
    project_dir = Path(str(run["projectDir"]))
    stages = run.get("stages") or []
    media_operations = run.get("mediaOperations") or []
    result = run.get("result") if isinstance(run.get("result"), dict) else {}
    output.parent.mkdir(parents=True, exist_ok=True)

    pdf = TestbedPDF(title="Morpheus Wire - Terminal Pipeline Testbed")
    pdf.add_page()
    pdf.heading("Terminal Pipeline Testbed Report", size=16)
    pdf.note(
        "This artifact is generated only by the terminal testbed. It reports the active "
        "graph-v5 Phase 0-5 path; paid media renders remain separate, explicitly authorized "
        "operations."
    )

    pdf.section("Run identity")
    _table(
        pdf,
        ("Field", "Value"),
        (
            ("Run ID", run.get("runId", "")),
            ("Mode", run.get("mode", "")),
            ("Status", run.get("status", "")),
            ("Started", run.get("startedAt", "")),
            ("Updated", run.get("updatedAt", "")),
            ("Project", run.get("projectDir", "")),
            ("Artifacts", run.get("artifactDir", "")),
            ("Content policy", run.get("contentPolicy", "")),
            ("Central log", run.get("centralLog", "")),
        ),
        widths=(1.3, 4.7),
    )

    pdf.section("Phase result matrix")
    _table(
        pdf,
        ("Phase", "Stage", "Status", "Seconds", "Inputs", "Outputs", "Checks"),
        (
            (
                stage.get("phase", ""),
                stage.get("label", ""),
                stage.get("status", ""),
                stage.get("durationSeconds", ""),
                len(stage.get("inputs") or []),
                len(stage.get("outputs") or []),
                (
                    f"{sum(c.get('status') == 'passed' for c in stage.get('checks') or [])}/"
                    f"{len(stage.get('checks') or [])}"
                ),
            )
            for stage in stages
        ),
        widths=(0.5, 2.4, 0.8, 0.7, 0.6, 0.7, 0.7),
    )
    pdf.heading("Separate media operations", size=10)
    _table(
        pdf,
        ("Operation", "Status", "Seconds", "Inputs", "Outputs", "Complete"),
        (
            (
                operation.get("operation", ""),
                operation.get("status", ""),
                operation.get("durationSeconds", ""),
                len(operation.get("inputs") or []),
                len(operation.get("outputs") or []),
                (operation.get("report") or {}).get("complete", ""),
            )
            for operation in media_operations
        ),
        widths=(1.4, 0.8, 0.8, 0.7, 0.7, 0.8),
    )

    ensemble_report_path = project_dir / "reports" / "ensemble_run.json"
    agent_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {}
    if ensemble_report_path.is_file():
        ensemble = _read_json(ensemble_report_path)
        agent_calls = [item for item in ensemble.get("agentCalls") or [] if isinstance(item, dict)]
        usage = ensemble.get("usage") if isinstance(ensemble.get("usage"), dict) else {}
    pdf.section("LLM / structured-agent call ledger")
    if usage:
        tokens = usage.get("tokens") if isinstance(usage.get("tokens"), dict) else {}
        pdf.note(
            f"Calls={len(agent_calls)}; totalTokens={tokens.get('total', 0)}; "
            f"costUsd={usage.get('costUsd', 0)}; unpricedCalls={usage.get('unpricedCalls', 0)}."
        )
    _table(
        pdf,
        ("#", "Role", "Schema", "Attempt", "Contract", "Downstream", "Tokens", "Cost source"),
        (
            (
                call.get("sequence", ""),
                call.get("role", ""),
                call.get("schema", ""),
                call.get("attempt", ""),
                "accepted" if call.get("contract_accepted") else "rejected",
                call.get("downstream_validation", ""),
                call.get("total_tokens", 0),
                call.get("cost_source", ""),
            )
            for call in agent_calls
        ),
        widths=(0.35, 0.8, 1.55, 0.55, 0.8, 0.9, 0.65, 1.1),
    )

    total_fields = 0
    for stage in stages:
        phase = stage.get("phase", "?")
        label = stage.get("label", "")
        pdf.section(f"Phase {phase}: {label}")
        error = stage.get("error") if isinstance(stage.get("error"), dict) else None
        if error:
            pdf.note(
                f"Failure: {error.get('type')}; messageBytes={error.get('messageBytes')}; "
                f"messageSha256={error.get('messageSha256')}"
            )
        pdf.heading("Mechanical validation", size=10)
        _table(
            pdf,
            ("Check", "Status", "Evidence"),
            (
                (check.get("name", ""), check.get("status", ""), check.get("detail", ""))
                for check in stage.get("checks") or []
            ),
            widths=(2.2, 0.8, 3.0),
        )
        pdf.heading("Input artifact evidence", size=10)
        _table(
            pdf,
            ("Path", "Bytes", "SHA-256 / state"),
            (
                (
                    artifact.get("path", ""),
                    artifact.get("bytes", ""),
                    artifact.get("sha256") or artifact.get("hashState", ""),
                )
                for artifact in stage.get("inputs") or []
            ),
            widths=(2.7, 0.7, 2.6),
        )
        pdf.heading("Output artifact evidence", size=10)
        _table(
            pdf,
            ("Path", "Bytes", "SHA-256 / state"),
            (
                (
                    artifact.get("path", ""),
                    artifact.get("bytes", ""),
                    artifact.get("sha256") or artifact.get("hashState", ""),
                )
                for artifact in stage.get("outputs") or []
            ),
            widths=(2.7, 0.7, 2.6),
        )
        for inventory in stage.get("outputFields") or []:
            fields = inventory.get("fields") or []
            total_fields += len(fields)
            pdf.heading(f"Output fields: {inventory.get('artifact', '')}", size=9)
            _table(
                pdf,
                ("JSON field path", "Type", "Value / content evidence"),
                (
                    (field.get("field", ""), field.get("type", ""), field.get("value", ""))
                    for field in fields
                ),
                widths=(2.7, 0.7, 3.6),
            )

    for operation in media_operations:
        pdf.section(f"Media operation: {operation.get('operation', '')}")
        report = operation.get("report") if isinstance(operation.get("report"), dict) else {}
        _table(
            pdf,
            ("Field", "Value"),
            ((key, json.dumps(value, ensure_ascii=False, default=str)) for key, value in report.items()),
            widths=(1.5, 4.5),
        )
        pdf.heading("Output artifact evidence", size=10)
        _table(
            pdf,
            ("Path", "Bytes", "SHA-256 / state"),
            (
                (
                    artifact.get("path", ""),
                    artifact.get("bytes", ""),
                    artifact.get("sha256") or artifact.get("hashState", ""),
                )
                for artifact in operation.get("outputs") or []
            ),
            widths=(2.7, 0.7, 2.6),
        )
        for inventory in operation.get("outputFields") or []:
            fields = inventory.get("fields") or []
            total_fields += len(fields)
            pdf.heading(f"Output fields: {inventory.get('artifact', '')}", size=9)
            _table(
                pdf,
                ("JSON field path", "Type", "Value / content evidence"),
                (
                    (field.get("field", ""), field.get("type", ""), field.get("value", ""))
                    for field in fields
                ),
                widths=(2.7, 0.7, 3.6),
            )

    pdf.section("Terminal output")
    _table(
        pdf,
        ("Field", "Value"),
        (
            ("Graph hash", result.get("graphHash", "")),
            ("Completed phases", json.dumps(result.get("completedPhases") or [])),
            ("Agent calls", result.get("agentCallCount", len(agent_calls))),
            ("PDF", str(output)),
        ),
        widths=(1.5, 4.5),
    )

    pdf.output(str(output))
    return {
        "output": str(output),
        "pages": pdf.pages_count,
        "stageCount": len(stages),
        "mediaOperationCount": len(media_operations),
        "agentCallCount": len(agent_calls),
        "outputFieldCount": total_fields,
    }


__all__ = ["generate_pdf"]
