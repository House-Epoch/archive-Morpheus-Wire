# Test Reports (`docs/tests/`)

This directory holds **timestamped `Test_report` PDFs** — the mechanical
observability artifact emitted for local pipeline test runs.

## What gets written here

`Test_report_<project-id>_<UTC-timestamp>.pdf` — a US-Letter PDF that
mechanically records a full pipeline run:

- **all phases** (0 Onboard → 7 Export) with their inputs, API calls, outputs,
  and inter-phase handoffs (present/absent is shown for every phase, so a
  silently-skipped phase is visible rather than missing);
- the narrative graph drawn as a **strawman** (skeletal node-link diagram);
- the **frames table** — one row per frame: its input text + a thumbnail of the
  generated image;
- every **API send/receive** (the LLM/media prompt trace);
- the **continuity-contact ledger** (engine vs llm vs fallback);
- the full **image gallery** (frames, cast, locations, props) as scaled-down
  thumbnails;
- the event timeline, test outcomes, and log tails.

## Tracked vs. not tracked

The **PDFs are artifacts and are gitignored** (see `.gitignore`). The
report-*generating* behaviour **is** tracked:

| Tracked (the recording behaviour) | Not tracked (the artifacts) |
| --- | --- |
| `observability/pipeline_intake.py` — the single structured intake | `docs/tests/Test_report_*.pdf` |
| `scripts/generate_test_report.py` — the HTML→Chromium renderer | |
| `tests/conftest.py` — emits a report per pipeline test session | |
| `scripts/generate_full_pipeline_outputs_log_report.py` — text sibling | |

## How it's produced

- **Pytest:** `tests/conftest.py::pytest_sessionfinish` emits a `Test_report`
  here whenever a session produced a pipeline project (gated by
  `MORPHEUSWIRE_OBSERVABILITY_REPORTS`, default on).
- **Local probe / canonical run:** the local pipeline probe emits one here after
  a run.
- **Manually:**

  ```bash
  python scripts/generate_test_report.py --project <project_dir> --project-id <id>
  ```

Override the output directory with `MORPHEUSWIRE_TEST_REPORTS_DIR`.
Rendering uses headless Chromium (Playwright); if Chromium is unavailable it
falls back to an fpdf2 build so a report is always produced.
