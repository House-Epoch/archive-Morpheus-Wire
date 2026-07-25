"""Content-aware local evidence capture for terminal testbed runs."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from core.vendor_pins import vendor_lineage_summary
from pipeline.graph.v5.models import NarrativeGraphV5, stamp_content_hash


PROJECT_LABEL = "morpheuse-wire"
DEFAULT_CENTRAL_DOCS_DIR = Path(r"C:\Users\Nikoles\Dropbox\01-Central-Docs")
HASH_MAX_BYTES = 128 * 1024 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha_text(value: str) -> str:
    return _sha_bytes(value.encode("utf-8"))


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _artifact(path: Path, project_dir: Path) -> dict[str, Any]:
    stat = path.stat()
    record: dict[str, Any] = {
        "path": path.relative_to(project_dir).as_posix(),
        "bytes": stat.st_size,
        "mtimeNs": stat.st_mtime_ns,
    }
    if stat.st_size <= HASH_MAX_BYTES:
        record["sha256"] = _sha_bytes(path.read_bytes())
        record["hashState"] = "verified"
    else:
        record["sha256"] = ""
        record["hashState"] = "deferred_large_file"
    return record


def snapshot_project(project_dir: Path, *, excluded_root: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    if not project_dir.is_dir():
        return records
    for path in sorted(item for item in project_dir.rglob("*") if item.is_file()):
        try:
            path.relative_to(excluded_root)
            continue
        except ValueError:
            pass
        if path.suffix.lower() in {".sqlite", ".sqlite3", ".db"} or path.name.endswith(
            (".sqlite3-wal", ".sqlite3-shm", ".db-wal", ".db-shm", ".tmp", ".partial", ".lock")
        ):
            continue
        record = _artifact(path, project_dir)
        records[record["path"]] = record
    return records


def _matches(relative: str, patterns: Iterable[str]) -> bool:
    path = Path(relative)
    return any(path.match(pattern) for pattern in patterns)


PHASE_INPUT_PATTERNS: dict[int, tuple[str, ...]] = {
    0: ("source_files/onboarding_config.json", "source_files/*"),
    1: (
        "source_files/onboarding_config.json",
        "source_files/source_freeze.v1.json",
        "source_files/normalized/*",
        "graph/narrative_graph.v5.json",
        "story_atom/**/*",
    ),
    2: (
        "graph/narrative_graph.v5.json",
        "reports/agent_outputs/*.json",
        "reports/storyatom_usage_*.json",
        "story_atom/**/*",
    ),
    3: (
        "graph/narrative_graph.v5.json",
        "spatial/**/*",
        "reports/agent_outputs/*.json",
        "reports/storyatom_usage_*.json",
        "story_atom/**/*",
    ),
    4: ("graph/narrative_graph.v5.json", "spatial/**/*", "reports/agent_outputs/*.json"),
    5: ("graph/narrative_graph.v5.json", "spatial/**/*", "reports/**/*"),
}


PHASE_LABELS = {
    0: "Source freeze",
    1: "World / Story / Scene / Cast",
    2: "Prop / Spatial BUILD",
    3: "Beat / ACTS",
    4: "Story Atom frame images",
    5: "Scope media plan",
}


def _display_value(value: Any, *, include_content: bool) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        encoded = value.encode("utf-8")
        if include_content:
            return value
        return f"<content omitted; bytes={len(encoded)} sha256={_sha_bytes(encoded)}>"
    return str(value)


def flatten_json(value: Any, *, include_content: bool, prefix: str = "$") -> list[dict[str, Any]]:
    """Inventory every JSON container and leaf without losing field paths."""

    rows: list[dict[str, Any]] = []
    if isinstance(value, dict):
        rows.append({"field": prefix, "type": "object", "value": f"{len(value)} keys"})
        for key, child in value.items():
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            rows.extend(
                flatten_json(child, include_content=include_content, prefix=f"{prefix}/{escaped}")
            )
    elif isinstance(value, list):
        rows.append({"field": prefix, "type": "array", "value": f"{len(value)} items"})
        for index, child in enumerate(value):
            rows.extend(
                flatten_json(child, include_content=include_content, prefix=f"{prefix}/{index}")
            )
    else:
        rows.append(
            {
                "field": prefix,
                "type": type(value).__name__ if value is not None else "null",
                "value": _display_value(value, include_content=include_content),
            }
        )
    return rows


_MISSING = object()


def flatten_json_delta(
    before: Any,
    after: Any,
    *,
    include_content: bool,
    prefix: str = "$",
) -> list[dict[str, Any]]:
    """Inventory changed/new/deleted fields rather than repeating an entire checkpoint."""

    if before is _MISSING:
        return flatten_json(after, include_content=include_content, prefix=prefix)
    if type(before) is not type(after):
        return flatten_json(after, include_content=include_content, prefix=prefix)
    if isinstance(after, dict):
        rows: list[dict[str, Any]] = []
        for key in dict.fromkeys((*before.keys(), *after.keys())):
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            child_prefix = f"{prefix}/{escaped}"
            if key not in after:
                rows.append({"field": child_prefix, "type": "deleted", "value": "<deleted>"})
            elif key not in before:
                rows.extend(
                    flatten_json(after[key], include_content=include_content, prefix=child_prefix)
                )
            else:
                rows.extend(
                    flatten_json_delta(
                        before[key],
                        after[key],
                        include_content=include_content,
                        prefix=child_prefix,
                    )
                )
        return rows
    if isinstance(after, list):
        rows = []
        for index in range(max(len(before), len(after))):
            child_prefix = f"{prefix}/{index}"
            if index >= len(after):
                rows.append({"field": child_prefix, "type": "deleted", "value": "<deleted>"})
            elif index >= len(before):
                rows.extend(
                    flatten_json(after[index], include_content=include_content, prefix=child_prefix)
                )
            else:
                rows.extend(
                    flatten_json_delta(
                        before[index],
                        after[index],
                        include_content=include_content,
                        prefix=child_prefix,
                    )
                )
        return rows
    if before == after:
        return []
    return flatten_json(after, include_content=include_content, prefix=prefix)


def _json_snapshots(project_dir: Path, artifacts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    snapshots: dict[str, Any] = {}
    for relative in artifacts:
        if not relative.lower().endswith(".json"):
            continue
        try:
            snapshots[relative] = json.loads((project_dir / relative).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
    return snapshots


def _field_inventories(
    project_dir: Path,
    outputs: list[dict[str, Any]],
    *,
    include_content: bool,
    before_json: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    inventories: list[dict[str, Any]] = []
    for artifact in outputs:
        if not artifact["path"].lower().endswith(".json"):
            continue
        path = project_dir / artifact["path"]
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        fields = flatten_json_delta(
            (before_json or {}).get(artifact["path"], _MISSING),
            payload,
            include_content=include_content,
        )
        if fields:
            inventories.append({"artifact": artifact["path"], "fields": fields})
    return inventories


def _check(name: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "status": "passed" if passed else "failed", "detail": detail}


def _cast_reference_inventory(graph: NarrativeGraphV5) -> tuple[set[str], set[str], list[str]]:
    """Return declared, referenced, and unresolved cast IDs for evidence checks."""

    cast_ids = {item.cast_id for item in graph.cast}
    referenced_cast_ids = {
        cast_id
        for scene in graph.scenes
        for cast_id in scene.cast_ids
    }
    referenced_cast_ids.update(
        line.speaker_id for line in graph.dialogue if line.speaker_id
    )
    referenced_cast_ids.update(
        note.cast_id
        for beat in graph.beats
        for note in beat.performance
        if note.cast_id
    )
    return cast_ids, referenced_cast_ids, sorted(referenced_cast_ids - cast_ids)


def validate_phase(project_dir: Path, phase: int) -> list[dict[str, Any]]:
    """Run graph-v5-specific mechanical checks after one terminal stage."""

    checks: list[dict[str, Any]] = []
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    checks.append(_check("graph checkpoint exists", graph_path.is_file(), graph_path.as_posix()))
    if not graph_path.is_file():
        return checks
    try:
        graph = NarrativeGraphV5.model_validate_json(graph_path.read_text(encoding="utf-8"))
        checks.append(_check("graph schema validation", True, "NarrativeGraphV5 accepted"))
    except Exception as exc:  # noqa: bare-except-ok - converted into a failed validation check
        checks.append(_check("graph schema validation", False, type(exc).__name__))
        return checks
    restamped = stamp_content_hash(graph)
    checks.append(
        _check(
            "graph content hash",
            restamped.content_hash == graph.content_hash,
            graph.content_hash,
        )
    )
    if phase >= 0:
        freeze = project_dir / "source_files" / "source_freeze.v1.json"
        checks.append(_check("frozen source manifest", freeze.is_file(), freeze.as_posix()))
        checks.append(_check("source references", bool(graph.sources), f"count={len(graph.sources)}"))
        lineage_passed, lineage_detail = vendor_lineage_summary()
        checks.append(_check("vendor lineage", lineage_passed, lineage_detail))
    if phase >= 1:
        cast_ids, referenced_cast_ids, unresolved_cast_ids = _cast_reference_inventory(graph)
        checks.extend(
            (
                _check("story events", bool(graph.events), f"count={len(graph.events)}"),
                _check("world locations", bool(graph.locations), f"count={len(graph.locations)}"),
                _check("scene coverage", bool(graph.scenes), f"count={len(graph.scenes)}"),
                _check(
                    "cast reference coverage",
                    not unresolved_cast_ids,
                    (
                        f"declared={len(cast_ids)} referenced={len(referenced_cast_ids)} "
                        f"unresolved={len(unresolved_cast_ids)}"
                    ),
                ),
            )
        )
        agent_outputs = list((project_dir / "reports" / "agent_outputs").glob("*.json"))
        storyatom_usage = list(project_dir.glob("story_atom/*/usage.json"))
        storyatom_snap = list((project_dir / "reports").glob("storyatom_usage_*.json"))
        # Observability: either in-process ensemble calls or harvested Story Atom usage.
        # Note: reports/ensemble_run.json is written after all phases complete, so
        # stage validation must not require it mid-run.
        obs_ok = bool(agent_outputs) or bool(storyatom_usage) or bool(storyatom_snap)
        checks.append(
            _check(
                "agent observability artifacts",
                obs_ok,
                (
                    f"agent_outputs={len(agent_outputs)} "
                    f"storyatom_usage={len(storyatom_usage)} "
                    f"usage_snapshots={len(storyatom_snap)}"
                ),
            )
        )
    if phase >= 2:
        spatial_degraded = graph.spatial_world.status == "failed"
        degraded_report = project_dir / "reports" / "spatial_degraded.json"
        checks.extend(
            (
                _check("prop coverage", bool(graph.props), f"count={len(graph.props)}"),
                _check(
                    "spatial handoff ready",
                    graph.spatial_world.status == "built"
                    or (spatial_degraded and degraded_report.is_file()),
                    f"status={graph.spatial_world.status}",
                ),
                _check(
                    "location spatial coverage",
                    len(graph.spatial_world.construct_ref_map) >= len(graph.locations)
                    and all(location.camera_views for location in graph.locations),
                    (
                        f"constructs={len(graph.spatial_world.construct_ref_map)} "
                        f"locations={len(graph.locations)}"
                    ),
                ),
            )
        )
    if phase >= 3:
        compiled = [beat for beat in graph.beats if beat.act.status == "compiled"]
        descriptive = [beat for beat in graph.beats if beat.act.status == "failed"]
        degraded = graph.spatial_world.status == "failed"
        approved_scene_ids = {scene.scene_id for scene in graph.scenes}
        beat_scene_ids = {beat.scene_id for beat in graph.beats}
        uncovered_scene_ids = sorted(approved_scene_ids - beat_scene_ids)
        a_only = all(
            not line.lstrip().startswith("K ") for beat in graph.beats for line in beat.act.lines
        )
        checks.extend(
            (
                _check("beat coverage", bool(graph.beats), f"count={len(graph.beats)}"),
                _check(
                    "scene beat coverage",
                    not uncovered_scene_ids,
                    (
                        f"scenes={len(approved_scene_ids)} covered={len(beat_scene_ids)} "
                        f"uncovered={len(uncovered_scene_ids)}"
                    ),
                ),
                _check(
                    "compiled or descriptive acts",
                    bool(graph.beats)
                    and (
                        len(compiled) == len(graph.beats)
                        or (degraded and len(descriptive) == len(graph.beats))
                    ),
                    (
                        f"compiled={len(compiled)} descriptive={len(descriptive)} "
                        f"beats={len(graph.beats)}"
                    ),
                ),
                _check("ACTS are camera-free", a_only, "no K statements"),
            )
        )
    if phase >= 4:
        grouped: dict[str, list[Any]] = {}
        for frame in graph.frames:
            grouped.setdefault(frame.beat_id, []).append(frame)
        authored_frames = bool(graph.beats) and bool(graph.frames) and all(
            bool(frame.image_prompt.strip()) for frame in graph.frames
        )
        checks.extend(
            (
                _check("authored frame coverage", authored_frames, f"frames={len(graph.frames)} beats={len(graph.beats)}"),
                _check(
                    "ActFrame or descriptive-frame lineage",
                    all(
                        (frame.act_frame is not None and frame.act_frame.content_hash)
                        or graph.spatial_world.status == "failed"
                        for frame in graph.frames
                    ),
                    f"frames={len(graph.frames)}",
                ),
                _check(
                    "authored frame selections",
                    all(
                        beat.timeline_slot.frames or beat.timeline_slot.frame_ids
                        for beat in graph.beats
                        if beat.beat_id in grouped
                    ),
                    f"frameBeats={len(grouped)}",
                ),
            )
        )
    if phase >= 5:
        plan = project_dir / "reports" / "phase5_plan.json"
        checks.append(_check("phase-5 plan artifact", plan.is_file(), plan.as_posix()))
    return checks


@dataclass
class StageEvidence:
    phase: int
    label: str
    status: str
    startedAt: str
    finishedAt: str = ""
    durationSeconds: float = 0.0
    inputs: list[dict[str, Any]] = field(default_factory=list)
    outputs: list[dict[str, Any]] = field(default_factory=list)
    outputFields: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, Any] | None = None


class EvidenceRecorder:
    """Persist a safe event stream and stage-by-stage testbed manifest."""

    def __init__(
        self,
        *,
        project_dir: Path,
        artifact_dir: Path,
        run_id: str,
        mode: str,
        command: dict[str, Any],
        include_content: bool,
        central_docs_dir: Path | None,
        progress_callback: Any = None,
    ) -> None:
        self.project_dir = project_dir.resolve()
        self.artifact_dir = artifact_dir.resolve()
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.mode = mode
        self.command = command
        self.include_content = include_content
        self.progress_callback = progress_callback
        self.started_at = utc_now()
        self.stages: list[StageEvidence] = []
        self.operations: list[dict[str, Any]] = []
        self.events_path = self.artifact_dir / "terminal_events.jsonl"
        self.manifest_path = self.artifact_dir / "run.json"
        self.command_path = self.artifact_dir / "command.json"
        self.central_log_path: Path | None = None
        central = central_docs_dir
        if central is not None:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.central_log_path = central / PROJECT_LABEL / "logs" / f"{stamp}_pipeline-testbed.log"
            self.central_log_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_json(self.command_path, command)
        self.event("run_started", status="running")
        self.write_manifest(status="running")

    def event(self, event: str, **fields: Any) -> None:
        payload = {
            "timestamp": utc_now(),
            "event": event,
            "runId": self.run_id,
            "mode": self.mode,
            **fields,
        }
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        if self.central_log_path is not None:
            with self.central_log_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        if self.progress_callback is not None:
            self.progress_callback(payload)

    def write_manifest(self, *, status: str, result: dict[str, Any] | None = None) -> None:
        _atomic_json(
            self.manifest_path,
            {
                "schemaVersion": 1,
                "pipeline": "morpheus_wire_v0.2.1_graph_v5",
                "driver": "terminal_testbed",
                "runId": self.run_id,
                "mode": self.mode,
                "status": status,
                "startedAt": self.started_at,
                "updatedAt": utc_now(),
                "projectDir": str(self.project_dir),
                "artifactDir": str(self.artifact_dir),
                "contentPolicy": (
                    "consent_backed_exact"
                    if self.include_content
                    else "content_free_field_inventory"
                ),
                "centralLog": str(self.central_log_path) if self.central_log_path else "",
                "stages": [asdict(item) for item in self.stages],
                "mediaOperations": self.operations,
                "result": result or {},
            },
        )

    def start_stage(self, phase: int) -> dict[str, Any]:
        before = snapshot_project(self.project_dir, excluded_root=self.artifact_dir)
        patterns = PHASE_INPUT_PATTERNS[phase]
        inputs = [record for relative, record in before.items() if _matches(relative, patterns)]
        stage = StageEvidence(
            phase=phase,
            label=PHASE_LABELS[phase],
            status="running",
            startedAt=utc_now(),
            inputs=inputs,
        )
        self.stages.append(stage)
        self.event("stage_started", phase=phase, label=stage.label, inputCount=len(inputs))
        self.write_manifest(status="running")
        return {
            "stage": stage,
            "before": before,
            "beforeJson": _json_snapshots(self.project_dir, before),
            "clock": time.monotonic(),
        }

    def finish_stage(self, context: dict[str, Any]) -> None:
        stage: StageEvidence = context["stage"]
        after = snapshot_project(self.project_dir, excluded_root=self.artifact_dir)
        before: dict[str, dict[str, Any]] = context["before"]
        outputs = [
            record
            for relative, record in after.items()
            if relative not in before
            or record.get("sha256") != before[relative].get("sha256")
            or record.get("bytes") != before[relative].get("bytes")
        ]
        stage.status = "passed"
        stage.finishedAt = utc_now()
        stage.durationSeconds = round(time.monotonic() - context["clock"], 3)
        stage.outputs = outputs
        stage.outputFields = _field_inventories(
            self.project_dir,
            outputs,
            include_content=self.include_content,
            before_json=context.get("beforeJson"),
        )
        stage.checks = validate_phase(self.project_dir, stage.phase)
        if any(item["status"] == "failed" for item in stage.checks):
            stage.status = "failed"
        self.event(
            "stage_finished",
            phase=stage.phase,
            status=stage.status,
            durationSeconds=stage.durationSeconds,
            outputCount=len(outputs),
            checkCount=len(stage.checks),
            failedChecks=sum(item["status"] == "failed" for item in stage.checks),
        )
        self.write_manifest(status="running")

    def fail_stage(self, context: dict[str, Any], exc: BaseException) -> None:
        stage: StageEvidence = context["stage"]
        message = str(exc)
        stage.status = "failed"
        stage.finishedAt = utc_now()
        stage.durationSeconds = round(time.monotonic() - context["clock"], 3)
        stage.error = {
            "type": type(exc).__name__,
            "messageBytes": len(message.encode("utf-8")),
            "messageSha256": _sha_text(message),
        }
        stage.checks = validate_phase(self.project_dir, stage.phase)
        self.event(
            "stage_finished",
            phase=stage.phase,
            status="failed",
            durationSeconds=stage.durationSeconds,
            errorType=type(exc).__name__,
            errorSha256=stage.error["messageSha256"],
        )
        self.write_manifest(status="failed")

    def start_media_operation(self, operation: str) -> dict[str, Any]:
        before = snapshot_project(self.project_dir, excluded_root=self.artifact_dir)
        record: dict[str, Any] = {
            "operation": operation,
            "status": "running",
            "startedAt": utc_now(),
            "finishedAt": "",
            "durationSeconds": 0.0,
            "inputs": list(before.values()),
            "outputs": [],
            "outputFields": [],
            "report": {},
        }
        self.operations.append(record)
        self.event("media_operation_started", operation=operation, inputCount=len(before))
        self.write_manifest(status="running")
        return {
            "record": record,
            "before": before,
            "beforeJson": _json_snapshots(self.project_dir, before),
            "clock": time.monotonic(),
        }

    def finish_media_operation(self, context: dict[str, Any], report: dict[str, Any]) -> None:
        record: dict[str, Any] = context["record"]
        before: dict[str, dict[str, Any]] = context["before"]
        after = snapshot_project(self.project_dir, excluded_root=self.artifact_dir)
        outputs = [
            artifact
            for relative, artifact in after.items()
            if relative not in before
            or artifact.get("sha256") != before[relative].get("sha256")
            or artifact.get("bytes") != before[relative].get("bytes")
        ]
        record.update(
            {
                "status": "passed" if report.get("complete") else "failed",
                "finishedAt": utc_now(),
                "durationSeconds": round(time.monotonic() - context["clock"], 3),
                "outputs": outputs,
                "outputFields": _field_inventories(
                    self.project_dir,
                    outputs,
                    include_content=self.include_content,
                    before_json=context.get("beforeJson"),
                ),
                "report": report,
            }
        )
        self.event(
            "media_operation_finished",
            operation=record["operation"],
            status=record["status"],
            durationSeconds=record["durationSeconds"],
            outputCount=len(outputs),
        )
        self.write_manifest(status="running")

    def fail_media_operation(self, context: dict[str, Any], exc: BaseException) -> None:
        record: dict[str, Any] = context["record"]
        message = str(exc)
        record.update(
            {
                "status": "failed",
                "finishedAt": utc_now(),
                "durationSeconds": round(time.monotonic() - context["clock"], 3),
                "error": {
                    "type": type(exc).__name__,
                    "messageBytes": len(message.encode("utf-8")),
                    "messageSha256": _sha_text(message),
                },
            }
        )
        self.event(
            "media_operation_finished",
            operation=record["operation"],
            status="failed",
            errorType=type(exc).__name__,
            errorSha256=record["error"]["messageSha256"],
        )
        self.write_manifest(status="failed")


def default_central_docs_dir() -> Path:
    return Path(os.getenv("CENTRAL_DOCS_DIR") or DEFAULT_CENTRAL_DOCS_DIR).resolve()


__all__ = [
    "EvidenceRecorder",
    "PHASE_LABELS",
    "default_central_docs_dir",
    "flatten_json",
    "utc_now",
    "validate_phase",
]
