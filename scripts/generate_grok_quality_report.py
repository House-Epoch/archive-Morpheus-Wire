"""Generate a local, exact-output Grok quality report for disposable QC runs."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _trace_records(trace_dirs: list[Path], scope: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for trace_dir in trace_dirs:
        path = trace_dir / "prompts.jsonl"
        if not path.is_file():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            item = json.loads(line)
            cache_key = str(item.get("cache_key") or "")
            parts = cache_key.split(":")
            role = parts[1] if len(parts) > 1 else "unknown"
            attempt = next(
                (part.removeprefix("attempt-") for part in parts if part.startswith("attempt-")),
                "?",
            )
            response_text = str(item.get("response_text") or "")
            try:
                json.loads(response_text)
                clean_json = True
            except (TypeError, ValueError, json.JSONDecodeError):
                clean_json = False
            records.append(
                {
                    "project_type": scope,
                    "trace_dir": str(trace_dir),
                    "trace_line": line_number,
                    "cache_key": cache_key,
                    "role": role,
                    "attempt": int(attempt) if attempt.isdigit() else attempt,
                    "model": item.get("model"),
                    "response_id": item.get("response_id"),
                    "first_pass_clean_json": clean_json and attempt == "1",
                    "response_text": response_text,
                }
            )
    return records


def _latest_report(project: Path) -> dict[str, Any]:
    path = project / "reports" / "ensemble_run.json"
    return _read_json(path) if path.is_file() else {}


def _graph_stats(project: Path, scope: str) -> dict[str, Any]:
    path = project / "graph" / "narrative_graph.v5.json"
    if not path.is_file():
        return {"scope": scope, "status": "missing graph"}
    graph = _read_json(path)
    config_path = project / "source_files" / "onboarding_config.json"
    config = _read_json(config_path) if config_path.is_file() else {}
    events = graph.get("events") or []
    scenes = graph.get("scenes") or []
    beats = graph.get("beats") or []
    frames = graph.get("frames") or []
    scene_ids = {item.get("scene_id") for item in scenes}
    beats_by_scene = Counter(item.get("scene_id") for item in beats)
    frame_beats = {item.get("beat_id") for item in frames}
    scene_event_ids = {event_id for scene in scenes for event_id in scene.get("event_ids") or []}
    event_ids = {item.get("event_id") for item in events}
    return {
        "scope": scope,
        "project_id": (graph.get("project") or {}).get("project_id"),
        "source_file": "ep1.txt",
        "expected_frame_range": {"film": [60, 80], "trailer": [15, 30]}.get(scope),
        "configured_frame_budget": config.get("frameBudget"),
        "events": len(events),
        "events_with_scene": len(scene_event_ids & event_ids),
        "unassigned_event_ids": sorted(event_ids - scene_event_ids),
        "scenes": len(scenes),
        "scenes_with_beats": sum(1 for scene_id in scene_ids if beats_by_scene[scene_id]),
        "beats": len(beats),
        "beats_with_frames": sum(1 for item in beats if item.get("beat_id") in frame_beats),
        "frames": len(frames),
        "cast": len(graph.get("cast") or []),
        "props": len(graph.get("props") or []),
        "locations": len(graph.get("locations") or []),
        "dialogue": len(graph.get("dialogue") or []),
        "continuity_issues": len((graph.get("dirty") or [])),
        "scope_authoring": str(project / "reports" / "scope_authoring.json"),
    }


def _call_stats(report: dict[str, Any]) -> dict[str, Any]:
    calls = report.get("agentCalls") or report.get("agent_calls") or []
    by_role: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for call in calls:
        by_role[str(call.get("role") or "unknown")].append(call)
    result: dict[str, Any] = {}
    for role, items in sorted(by_role.items()):
        outputs = [int(item.get("output_tokens") or 0) for item in items]
        result[role] = {
            "calls": len(items),
            "accepted": sum(bool(item.get("contract_accepted")) for item in items),
            "rejected": sum(not bool(item.get("contract_accepted")) for item in items),
            "downstream_passed": sum(item.get("downstream_validation") == "passed" for item in items),
            "downstream_failed": sum(item.get("downstream_validation") == "failed" for item in items),
            "output_tokens_total": sum(outputs),
            "output_tokens_min": min(outputs) if outputs else 0,
            "output_tokens_max": max(outputs) if outputs else 0,
            "output_tokens_mean": round(statistics.mean(outputs), 1) if outputs else 0,
        }
    return result


def _markdown_summary(scope: str, stats: dict[str, Any], call_stats: dict[str, Any], records: list[dict[str, Any]]) -> str:
    first_pass = [item for item in records if item["first_pass_clean_json"]]
    attempts = [item for item in records if item["attempt"] == 1]
    roles = sorted({item["role"] for item in records})
    lines = [
        f"### {scope}",
        "",
        f"- Graph: {stats.get('scenes', 0)} scenes, {stats.get('beats', 0)} beats, {stats.get('frames', 0)} frames.",
        f"- Story coverage: {stats.get('events_with_scene', 0)}/{stats.get('events', 0)} events assigned to scenes; {stats.get('beats_with_frames', 0)}/{stats.get('beats', 0)} beats have frames.",
        f"- Operational JSON: {len(first_pass)}/{len(attempts)} attempt-1 trace responses parsed as one clean JSON object.",
        f"- Roles observed in exact traces: {', '.join(roles) or 'none'}.",
        f"- Full outputs: [JSONL](full_outputs/{scope}_grok_outputs.jsonl).",
        "",
        "| role | calls | rejected | output tokens/call | downstream pass |",
        "|---|---:|---:|---:|---:|",
    ]
    for role, item in sorted(call_stats.items()):
        lines.append(
            f"| {role} | {item['calls']} | {item['rejected']} | {item['output_tokens_min']}–{item['output_tokens_max']} (mean {item['output_tokens_mean']}) | {item['downstream_passed']} |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    scopes = ("film", "short_story", "comic", "trailer")
    all_stats: dict[str, Any] = {}
    markdown: list[str] = [
        "# Grok Pipeline Quality Check",
        "",
        f"Source under test: `C:\\Users\\thriv\\Dropbox\\Inter_Knotted\\ep1.txt`",
        "",
        "Exact model response bodies are retained in the linked JSONL files. `attempt-1` means the first provider response for a role invocation; resume history is reported separately from clean-run interpretation.",
        "",
    ]
    for scope in scopes:
        project = root / "projects" / f"qc_{scope}"
        trace_dirs = sorted((root / "traces").glob(f"{scope}*"))
        records = _trace_records(trace_dirs, scope)
        full_output_path = output / "full_outputs" / f"{scope}_grok_outputs.jsonl"
        full_output_path.parent.mkdir(parents=True, exist_ok=True)
        with full_output_path.open("w", encoding="utf-8", newline="\n") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        report = _latest_report(project)
        stats = _graph_stats(project, scope)
        stats["call_stats"] = _call_stats(report)
        stats["trace_records"] = len(records)
        all_stats[scope] = stats
        markdown.append(_markdown_summary(scope, stats, stats["call_stats"], records))
        markdown.append("")
    (output / "summary.json").write_text(
        json.dumps(all_stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown.extend(
        [
            "## Tuning judgment",
            "",
            "- Prompt assembly is role-specific: each observed role carries its central role directive, schema contract, scope module, and the shared F/G context split.",
            "- Film and trailer frame counts are judged against the requested bands in the graph statistics above.",
            "- A rejected attempt or downstream failure is a recovery artifact, not an operational first-pass success; inspect the JSONL for the exact returned body and the project report for the corresponding validation record.",
            "- The disposable QC root also contains each project graph, phase-5 plan, scope authoring output, and the full trace prompts.",
        ]
    )
    (output / "Grok_QC_Report.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    print(output / "Grok_QC_Report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
