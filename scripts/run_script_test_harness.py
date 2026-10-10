#!/usr/bin/env python3
"""CLI Entrypoint for the Film Script Testing and Benchmarking Harness.

Usage:
    python scripts/run_script_test_harness.py
    python scripts/run_script_test_harness.py --scripts-dir "c:\\Users\\Nikoles\\Downloads\\film scripts"
    python scripts/run_script_test_harness.py --cli agy
    python scripts/run_script_test_harness.py --cli codex
    python scripts/run_script_test_harness.py --cli grok
    python scripts/run_script_test_harness.py --cli all
    python scripts/run_script_test_harness.py --no-live
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.testing.film_script_harness import HarnessBenchmarkReport, ScriptTestingHarness
from pipeline.llm.local_cli_adapters import LocalCLIManager

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Morpheus Wire & Story Atom Film Script Testing & Benchmarking Harness."
    )
    parser.add_argument(
        "--scripts-dir",
        type=str,
        default=r"c:\Users\Nikoles\Downloads\film scripts",
        help="Path to folder containing film scripts (.docx, .txt, .pdf, .md).",
    )
    parser.add_argument(
        "--script",
        type=str,
        default="",
        help="Path to a single script file to test.",
    )
    parser.add_argument(
        "--cli",
        type=str,
        default="auto",
        choices=["auto", "agy", "codex", "grok", "claude", "kimi", "all"],
        help="CLI engine to test/benchmark against (default: auto).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        default=False,
        help="Force live LLM reasoning queries through installed provider CLIs.",
    )
    parser.add_argument(
        "--no-live",
        action="store_true",
        default=False,
        help="Disable live CLI subprocess calls and run fast deterministic local compiler.",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="",
        help="Directory to save benchmark reports.",
    )
    return parser.parse_args()


def print_overall_matrix(reports: List[HarnessBenchmarkReport]) -> None:
    print("\n" + "=" * 120)
    print("📊 MORPHEUS WIRE & STORY ATOM — FILM SCRIPT BENCHMARK SUMMARY MATRIX")
    print("=" * 120)
    header = (
        f"{'SCRIPT NAME':<34} | {'CLI':<6} | {'STATUS':<7} | {'SCORE':<6} | "
        f"{'CAST':<4} | {'LOC':<3} | {'PROP':<4} | {'DLG(EVID)':<9} | {'DLGX(AUTH)':<10} | {'CHR':<4} | "
        f"{'TOTAL TIME':<10} | {'CLI GEN TIME'}"
    )
    print(header)
    print("-" * 120)
    for r in reports:
        nc = r.node_counts
        status_str = "🟢 PASS" if r.overall_status == "PASSED" else "🔴 FAIL"
        cli_time_str = f"{r.cli_elapsed_seconds:.3f}s" if r.cli_elapsed_seconds > 0 else "-"
        row = (
            f"{r.script_name[:33]:<34} | "
            f"{r.cli_provider[:6]:<6} | "
            f"{status_str:<7} | "
            f"{r.health_score:>5.1f}% | "
            f"{nc.get('cast', 0):>4} | "
            f"{nc.get('locations', 0):>3} | "
            f"{nc.get('props', 0):>4} | "
            f"{nc.get('dialogue', 0):>9} | "
            f"{nc.get('dlgx', 0):>10} | "
            f"{nc.get('chrono', 0):>4} | "
            f"{r.elapsed_seconds:>9.3f}s | "
            f"{cli_time_str}"
        )
        print(row)
    print("=" * 120 + "\n")


def main() -> int:
    args = parse_args()
    out_dir = Path(args.output_dir) if args.output_dir else (REPO_ROOT / "reports" / "script_benchmarks")
    harness = ScriptTestingHarness(output_dir=out_dir)

    # Determine script targets
    script_files: List[Path] = []
    if args.script:
        sp = Path(args.script).resolve()
        if not sp.is_file():
            print(f"Error: Specified script file not found: {sp}", file=sys.stderr)
            return 1
        script_files.append(sp)
    else:
        sd = Path(args.scripts_dir).resolve()
        if not sd.is_dir():
            print(f"Error: Scripts directory not found: {sd}", file=sys.stderr)
            return 1
        supported = {".docx", ".txt", ".md", ".pdf"}
        script_files = [f for f in sorted(sd.iterdir()) if f.suffix.lower() in supported and f.is_file()]
        if not script_files:
            print(f"Error: No supported script files (.docx, .txt, .pdf, .md) found in {sd}", file=sys.stderr)
            return 1

    # Determine CLI engines
    mgr = LocalCLIManager()
    clis_to_run: List[str] = []
    if args.cli == "all":
        installed_clis = [name for name, a in mgr.adapters.items() if a.is_installed()]
        clis_to_run = installed_clis if installed_clis else ["agy", "codex", "grok"]
    else:
        clis_to_run = [args.cli]

    # Live execution policy:
    # If explicitly --no-live, disable live queries.
    # Otherwise, if --live is passed or a specific CLI engine is targeted, run live reasoning.
    run_live = False
    if not args.no_live:
        run_live = args.live or (args.cli in ["agy", "codex", "grok", "all"])

    print(
        f"🚀 Starting Script Testing Harness on {len(script_files)} script(s) "
        f"across CLI(s): {', '.join(clis_to_run)} [Mode: {'🟢 LIVE INFERENCE' if run_live else '⚪ LOCAL SYNTHESIS'}]"
    )
    all_reports: List[HarnessBenchmarkReport] = []

    for cli_engine in clis_to_run:
        for sf in script_files:
            print(f"\n▶ Running test harness on '{sf.name}' using CLI '{cli_engine}' (Live={run_live})...")
            try:
                report = harness.run_benchmark(sf, cli_name=cli_engine, live=run_live)
                print(report.format_console_summary())
                all_reports.append(report)
            except Exception as exc:
                print(f"🔴 Execution error on '{sf.name}': {exc}", file=sys.stderr)
                import traceback
                traceback.print_exc()

    print_overall_matrix(all_reports)

    # Save aggregated markdown report
    md_path = out_dir / f"benchmark_summary_{int(time.time())}.md"
    md_lines: List[str] = [
        "# Morpheus Wire & Story Atom Film Script Benchmark Report",
        f"**Date:** {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}\n",
        "| Script | CLI Provider | Status | Health Score | Cast | Locations | Props | Dialogue (Evidence) | DLGX (Authored) | Chrono Happenings | Total Operational Time | CLI Gen Time |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in all_reports:
        nc = r.node_counts
        st = "🟢 PASSED" if r.overall_status == "PASSED" else "🔴 FAILED"
        cli_time = f"{r.cli_elapsed_seconds:.3f}s" if r.cli_elapsed_seconds > 0 else "-"
        md_lines.append(
            f"| `{r.script_name}` | `{r.cli_provider}` | {st} | {r.health_score}% | "
            f"{nc.get('cast', 0)} | {nc.get('locations', 0)} | {nc.get('props', 0)} | "
            f"{nc.get('dialogue', 0)} | {nc.get('dlgx', 0)} | {nc.get('chrono', 0)} | "
            f"{r.elapsed_seconds:.3f}s | {cli_time} |"
        )
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"📄 Full Markdown report written to: {md_path}")

    # Return exit code based on overall status
    has_failure = any(r.overall_status != "PASSED" for r in all_reports)
    return 1 if has_failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
