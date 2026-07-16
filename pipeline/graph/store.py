"""
Graph Store — Persistence layer for the NarrativeGraph
=======================================================

JSON-file-backed graph store. The master graph lives at
`graph/narrative_graph.json` in the project directory.

Morpheus interacts with the graph exclusively through this module.
All mutations are atomic (write-to-temp, then rename).
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from .errors import GraphSchemaDriftError
from .schema import (
    GRAPH_SCHEMA_VERSION,
    NarrativeGraph,
    ProjectNode,
)


def _drift_from_validation_error(
    exc: ValidationError, *, schema_class: str, context: str
) -> GraphSchemaDriftError:
    """Convert a pydantic ValidationError into a GraphSchemaDriftError.

    Extracts the first validation error so callers see a structured
    field_path / error_msg instead of a raw multi-line dump. See
    ``docs/inspections/graph_state_persistence_2026-04-23.md`` Section 5 Fix 3C.
    """
    errors = exc.errors()
    first = errors[0] if errors else None
    field_path = None
    error_msg = None
    if first is not None:
        loc = first.get("loc") or ()
        field_path = ".".join(str(part) for part in loc) or None
        error_msg = first.get("msg") or None
    return GraphSchemaDriftError(
        f"{schema_class} schema drift during {context}",
        schema_class=schema_class,
        field_path=field_path,
        error_msg=error_msg,
    )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _new_cast_bible(*, run_id: str = "", sequence_id: str = "") -> dict[str, Any]:
    return {
        "characters": {},
        "locations": {},
        "version": _now_iso(),
        "run_id": run_id or None,
        "sequence_id": sequence_id or None,
    }


def _cast_bible_matches(candidate: dict[str, Any], *, run_id: str = "", sequence_id: str = "") -> bool:
    if run_id and candidate.get("run_id") != run_id:
        return False
    if sequence_id and candidate.get("sequence_id") != sequence_id:
        return False
    return True


def _raw_model_data(value, _seen=None, _depth=0):
    """Recursively unwrap Pydantic models without invoking serializers.

    Cycle- and depth-guarded. Once continuity/anchor refs are attached, the
    graph holds a back-reference that makes a container reappear within its own
    ancestry — and it runs through a dict/list, not a model, so model-only
    tracking missed it and the recursion blew the C stack (CPython surfaces that
    on Windows as a baffling ``SystemError: unknown opcode 255``, before any high
    depth limit is reached). We track EVERY container (model, dict, list, tuple,
    set) by object id along the current descent path, backtracked on exit, and
    break on the first repeat. The 40-level backstop is far above legitimate
    graph nesting yet well below the stack-overflow threshold, covering any
    pathological non-cyclic depth too.
    """
    if _seen is None:
        _seen = set()
    if _depth > 40:
        return None
    if isinstance(value, (BaseModel, dict, list, tuple, set)):
        vid = id(value)
        if vid in _seen:
            return None
        _seen.add(vid)
        try:
            if isinstance(value, BaseModel):
                return {
                    field_name: _raw_model_data(getattr(value, field_name), _seen, _depth + 1)
                    for field_name in value.__class__.model_fields
                }
            if isinstance(value, dict):
                return {key: _raw_model_data(item, _seen, _depth + 1) for key, item in value.items()}
            return [_raw_model_data(item, _seen, _depth + 1) for item in value]
        finally:
            _seen.discard(vid)
    return value


def _backfill_provenance(node_dict: dict, fallback_source: str) -> None:
    """Ensure a serialized node dict carries non-empty provenance.source_prose_chunk.

    Defensive fix for the graph_state_persistence 2026-04-23 M3 category:
    older generation paths occasionally created nodes with a default
    Provenance(source_prose_chunk=""). Rather than hunting every creation
    site, we backfill at the load boundary so old or partially-enriched
    graphs never fail validation on save.
    """
    if not isinstance(node_dict, dict):
        return
    prov = node_dict.get("provenance")
    if not isinstance(prov, dict):
        prov = {}
    if not str(prov.get("source_prose_chunk") or "").strip():
        prov["source_prose_chunk"] = fallback_source
    if not str(prov.get("generated_by") or "").strip():
        prov["generated_by"] = "backfill"
    node_dict["provenance"] = prov


def migrate_graph_payload(raw: dict) -> dict:
    """Normalize older graph payloads before schema validation."""
    if not isinstance(raw, dict):
        return raw
    migrated = dict(raw)
    version = int(migrated.get("schema_version") or 1)
    if version < GRAPH_SCHEMA_VERSION:
        migrated["schema_version"] = GRAPH_SCHEMA_VERSION

    # Defensive provenance backfill — see _backfill_provenance docstring.
    for registry_name in (
        "cast",
        "locations",
        "props",
        "scenes",
        "frames",
        "dialogue",
        "cast_frame_states",
        "prop_frame_states",
        "location_frame_states",
    ):
        registry = migrated.get(registry_name)
        if not isinstance(registry, dict):
            continue
        for node_id, node in registry.items():
            if isinstance(node, dict):
                _backfill_provenance(
                    node,
                    fallback_source=f"(migrated {registry_name}:{node_id})",
                )

    # Edges also carry provenance, but the post-validator only checks edge_id,
    # not provenance.  We backfill anyway for completeness.
    for edge in migrated.get("edges", []):
        if isinstance(edge, dict):
            _backfill_provenance(
                edge, fallback_source="(migrated edge)"
            )

    return migrated


class _AutoFlushWatchdog:
    """Background thread that calls GraphStore.checkpoint() on an interval.

    Designed as a safety net: any mutation site that forgets to call
    checkpoint() gets flushed at most ``interval_seconds`` later. The
    checkpoint is fingerprint-gated, so quiet periods generate zero
    disk / Supabase traffic.
    """

    def __init__(
        self,
        store: "GraphStore",
        graph: NarrativeGraph,
        *,
        interval_seconds: float = 10.0,
    ) -> None:
        import threading

        self._store = store
        self._graph = graph
        self._interval = max(1.0, float(interval_seconds))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        import threading

        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="graph-autoflush", daemon=True
        )
        self._thread.start()

    def stop(self, *, final_flush: bool = True) -> None:
        """Signal the watchdog to exit. Final tick is an idempotent checkpoint."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(2.0, self._interval + 1.0))
        if final_flush:
            try:
                self._store.checkpoint(self._graph, reason="autoflush_stop")
            except Exception:  # noqa: BLE001 — safety net, never raise
                pass

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._store.checkpoint(self._graph, reason="autoflush_tick")
            except Exception:  # noqa: BLE001 — safety net, never raise
                pass


class GraphStore:
    """Read/write the master NarrativeGraph from/to disk."""

    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir)
        self.graph_dir = self.project_dir / "graph"
        self.graph_path = self.graph_dir / "narrative_graph.json"
        self.queue_dir = self.graph_dir / "assembly_queue"
        self.committed_dir = self.graph_dir / "committed"
        self.cast_bible_dir = self.graph_dir / "cast_bible"
        self.cast_bible_versions_dir = self.cast_bible_dir / "versions"
        self.cast_bible_latest_path = self.cast_bible_dir / "latest.json"
        self._graph: Optional[NarrativeGraph] = None
        # Default-on continuity observability: every phase reaches its project
        # through a GraphStore, so this is the one choke point that knows the
        # project dir before any contact point fires. The env override
        # (MORPHEUSWIRE_CONTINUITY_REPORT_DIR) still wins inside the recorder.
        try:
            from observability.continuity_report import set_default_report_dir

            set_default_report_dir(self.project_dir / "logs")
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass
        # Same choke point powers the default-on API prompt trace: land
        # <project>/logs/prompts.jsonl so the pipeline reports' "API
        # Operations" section is populated on deployed workers too (the env
        # override MORPHEUSWIRE_PROMPT_TRACE_DIR still wins inside the tracer).
        try:
            from pipeline.llm._prompt_trace import set_default_trace_dir

            set_default_trace_dir(self.project_dir / "logs")
        except Exception:  # noqa: BLE001 - observability never breaks the run
            pass
        # Fingerprint of the last successfully-saved graph JSON. Used by
        # checkpoint() to cheaply skip redundant writes when the graph is
        # unchanged since the last save — lets mutation sites call
        # checkpoint() freely ("save-often, write-rarely") without
        # thrashing disk + the Supabase snapshot sync.
        self._last_saved_hash: Optional[str] = None

    def ensure_dirs(self) -> None:
        """Create graph directories if they don't exist."""
        self.graph_dir.mkdir(parents=True, exist_ok=True)
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        self.committed_dir.mkdir(parents=True, exist_ok=True)
        self.cast_bible_dir.mkdir(parents=True, exist_ok=True)
        self.cast_bible_versions_dir.mkdir(parents=True, exist_ok=True)

    def exists(self) -> bool:
        """Check if a master graph file exists."""
        return self.graph_path.exists()

    def load(self) -> NarrativeGraph:
        """Load the master graph from disk."""
        if not self.graph_path.exists():
            raise FileNotFoundError(
                f"No master graph at {self.graph_path}. "
                "Use initialize() to create one."
            )
        raw = migrate_graph_payload(json.loads(self.graph_path.read_text(encoding="utf-8")))
        try:
            self._graph = NarrativeGraph.model_validate(raw)
        except ValidationError as exc:
            raise _drift_from_validation_error(
                exc, schema_class="NarrativeGraph", context="GraphStore.load"
            ) from exc
        return self._graph

    def save(self, graph: Optional[NarrativeGraph] = None) -> Path:
        """Atomically save the master graph to disk.

        Writes to a temp file first, then renames. This prevents
        corruption if the process is interrupted mid-write.
        """
        g = graph or self._graph
        if g is None:
            raise ValueError("No graph to save. Load or initialize first.")
        if not isinstance(g, NarrativeGraph):
            raise TypeError(f"Expected NarrativeGraph, got {type(g).__name__}")

        # Re-validate before writing so direct in-memory mutations cannot bypass
        # the canonical graph contract.
        raw = _raw_model_data(g)
        # Defensive provenance backfill — same boundary as migrate_graph_payload
        # so any in-memory creation path that forgets provenance doesn't blow up
        # validation (see graph_state_persistence_2026-04-23.md §Fix 3).
        for registry_name in (
            "cast", "locations", "props", "scenes", "frames",
            "dialogue",
        ):
            registry = raw.get(registry_name)
            if not isinstance(registry, dict):
                continue
            for node_id, node in registry.items():
                if isinstance(node, dict):
                    _backfill_provenance(
                        node,
                        fallback_source=f"(auto {registry_name}:{node_id})",
                    )
        for edge in raw.get("edges", []):
            if isinstance(edge, dict):
                _backfill_provenance(edge, fallback_source="(auto edge)")
        try:
            g = NarrativeGraph.model_validate(raw)
        except ValidationError as exc:
            raise _drift_from_validation_error(
                exc, schema_class="NarrativeGraph", context="GraphStore.save"
            ) from exc

        self.ensure_dirs()

        # Atomic write: temp file → rename
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self.graph_dir), suffix=".tmp", prefix="graph_"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(g.model_dump_json(indent=2))
            # Atomic replace — safe on both Windows and POSIX
            os.replace(tmp_path, str(self.graph_path))
        except Exception:
            # Clean up temp file on failure
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
            raise

        graph_schema_mode = str(os.getenv("MORPHEUSWIRE_GRAPH_SCHEMA") or "5").strip().lower()
        # v4 artifacts are optional migration tooling — only write them when
        # explicitly requested (4/v4/dual). Default schema 5 should not pay
        # the dual convert+write cost on every checkpoint.
        if graph_schema_mode in {"4", "v4", "dual"}:
            # v3 remains the compatibility read model while consumers migrate.
            # v4 is the strict authored source with projection references only.
            from pipeline.graph.v4.adapters import audit_v3_overlaps, v3_to_v4

            authored_v4 = v3_to_v4(g)
            v4_path = self.graph_dir / "narrative_graph.v4.json"
            fd_v4, tmp_v4 = tempfile.mkstemp(
                dir=str(self.graph_dir), suffix=".tmp", prefix="graph_v4_"
            )
            try:
                with os.fdopen(fd_v4, "w", encoding="utf-8") as stream:
                    stream.write(authored_v4.model_dump_json(indent=2))
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp_v4, v4_path)
            except BaseException:
                Path(tmp_v4).unlink(missing_ok=True)
                raise

            overlap_path = self.graph_dir / "schema_v4_overlap_audit.json"
            overlap_payload = {
                "schema": "morpheuswire.graph_overlap_audit.v1",
                "sourceSchemaVersion": GRAPH_SCHEMA_VERSION,
                "targetSchemaVersion": 4,
                "authoredContentHash": authored_v4.content_hash,
                "findings": audit_v3_overlaps(g),
            }
            fd_audit, tmp_audit = tempfile.mkstemp(
                dir=str(self.graph_dir), suffix=".tmp", prefix="graph_v4_audit_"
            )
            try:
                with os.fdopen(fd_audit, "w", encoding="utf-8") as stream:
                    json.dump(overlap_payload, stream, indent=2, ensure_ascii=False)
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp_audit, overlap_path)
            except BaseException:
                Path(tmp_audit).unlink(missing_ok=True)
                raise

        if graph_schema_mode in {"5", "v5", "dual"}:
            from pipeline.graph.v5.adapters import v3_to_v5
            from pipeline.ensemble.spec import uses_ensemble_engine

            v5_path = self.graph_dir / "narrative_graph.v5.json"
            onboarding_path = self.project_dir / "source_files" / "onboarding_config.json"
            try:
                onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                onboarding = {}
            # The direct ensemble owns graph-v5. Its retained media adapter may
            # still save graph-v3 paths, but must never project that compatibility
            # graph back over the authored v5 checkpoint.
            if not (v5_path.is_file() and uses_ensemble_engine(onboarding)):
                authored_v5 = v3_to_v5(g)
                fd_v5, tmp_v5 = tempfile.mkstemp(
                    dir=str(self.graph_dir), suffix=".tmp", prefix="graph_v5_"
                )
                try:
                    with os.fdopen(fd_v5, "w", encoding="utf-8") as stream:
                        stream.write(authored_v5.model_dump_json(indent=2))
                        stream.write("\n")
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(tmp_v5, v5_path)
                except BaseException:
                    Path(tmp_v5).unlink(missing_ok=True)
                    raise

        self._graph = g

        # Cache the serialized fingerprint so checkpoint() can skip the
        # next redundant save cheaply. We reuse the JSON we just wrote
        # rather than hashing the pydantic model twice.
        try:
            import hashlib
            self._last_saved_hash = hashlib.sha256(
                g.model_dump_json().encode("utf-8")
            ).hexdigest()
        except Exception:  # noqa: BLE001 — hash is an optimization
            self._last_saved_hash = None

        # Integrity: every save() immediately starts a Supabase upsert of the
        # graph snapshot + raw file. Without this, the pipeline's many
        # in-phase saves only reach the cloud at the worker's periodic
        # sync_project_tree (~30 s), so a mid-phase crash rolls back 30 s
        # of graph mutations. schedule_graph_snapshot_sync is a lazy import
        # and a no-op when persistence isn't configured, so tests and
        # Supabase-less runs stay fast. Fire-and-forget — caller never
        # blocks on the Supabase round-trip.
        try:
            from persistence.runtime import schedule_graph_snapshot_sync
        except Exception:
            schedule_graph_snapshot_sync = None  # type: ignore[assignment]
        if schedule_graph_snapshot_sync is not None:
            try:
                schedule_graph_snapshot_sync(
                    self.project_dir,
                    reason="graph_store_save",
                )
            except Exception:
                # Never let a Supabase hiccup break the on-disk save.
                pass

        return self.graph_path

    def checkpoint(
        self,
        graph: Optional[NarrativeGraph] = None,
        *,
        reason: str = "",
        force: bool = False,
    ) -> bool:
        """Idempotent save: write only if the graph changed since last save.

        Call this after ANY single mutation — frame recovery, validator
        fix, QA tidier link, agent-applied suggestion, UI edit. It's
        cheap when nothing changed (one JSON serialize + sha256) and
        falls through to the full atomic save when there's new work to
        persist.

        Returns True if the graph was written, False if skipped as
        unchanged. `force=True` bypasses the fingerprint check — use for
        the final flush of a batch where you want to stamp the sync
        timestamp even if no net change occurred.

        The fingerprint is SHA-256 of the pydantic JSON round-trip. If
        serialization fails for any reason (eg. schema drift), the
        fingerprint cache resets and the next checkpoint does a full
        save — fail-open, never silently skip a real change.
        """
        g = graph or self._graph
        if g is None:
            raise ValueError("No graph to checkpoint. Load or initialize first.")
        if not force:
            try:
                import hashlib
                current_hash = hashlib.sha256(
                    g.model_dump_json().encode("utf-8")
                ).hexdigest()
            except Exception:  # noqa: BLE001
                # Serialization hiccup — fall through to save() which
                # re-validates + surfaces the real error.
                current_hash = None
            if current_hash is not None and current_hash == self._last_saved_hash:
                return False
        self.save(g)
        return True

    def start_auto_flush_watchdog(
        self,
        graph: NarrativeGraph,
        *,
        interval_seconds: float = 10.0,
    ) -> "_AutoFlushWatchdog":
        """Start a background thread that calls checkpoint() every N seconds.

        Safety net for long-running mutation sequences where individual
        sites might forget to checkpoint. The watchdog is idempotent —
        if nothing changed between ticks, checkpoint returns False and
        no write happens. Stop it with ``watchdog.stop()`` when the
        work completes.

        Uses a daemon thread so a crash in the main loop doesn't keep
        the process alive; uses threading (not asyncio) so it works
        under CLI invocations of graph/* modules that don't have an
        event loop.
        """
        wd = _AutoFlushWatchdog(self, graph, interval_seconds=interval_seconds)
        wd.start()
        return wd

    def _atomic_write_text(self, output_path: Path, content: str) -> Path:
        """Atomically write text to disk using a temp file swap."""
        self.ensure_dirs()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(output_path.parent),
            suffix=".tmp",
            prefix=f"{output_path.stem}_",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.replace(tmp_path, str(output_path))
        except Exception:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return output_path

    def initialize(self, project_id: str, **kwargs) -> NarrativeGraph:
        """Create a new empty master graph."""
        self.ensure_dirs()
        project = ProjectNode(project_id=project_id, **kwargs)
        graph = NarrativeGraph(project=project)
        self._graph = graph
        self.save(graph)
        return graph

    def save_cast_bible(
        self,
        bible: dict[str, Any],
        *,
        run_id: str = "",
        sequence_id: str = "",
    ) -> Path:
        """Persist the latest cast bible and archive an immutable version."""
        resolved = json.loads(json.dumps(bible or _new_cast_bible()))
        if run_id:
            resolved["run_id"] = run_id
        if sequence_id:
            resolved["sequence_id"] = sequence_id
        if not resolved.get("version"):
            resolved["version"] = _now_iso()

        payload = json.dumps(resolved, indent=2, ensure_ascii=False)
        version_path = self.cast_bible_versions_dir / f"cast_bible_{_now_slug()}.json"
        self._atomic_write_text(version_path, payload)
        self._atomic_write_text(self.cast_bible_latest_path, payload)
        return self.cast_bible_latest_path

    def load_latest_cast_bible(
        self,
        run_id: str = "",
        sequence_id: str = "",
    ) -> Optional[dict[str, Any]]:
        """Load the newest matching cast bible snapshot."""

        if self.cast_bible_latest_path.exists():
            try:
                latest = json.loads(self.cast_bible_latest_path.read_text(encoding="utf-8"))
            except Exception:
                latest = None
            if isinstance(latest, dict) and _cast_bible_matches(latest, run_id=run_id, sequence_id=sequence_id):
                return latest

        if not self.cast_bible_versions_dir.exists():
            return None

        for path in sorted(self.cast_bible_versions_dir.glob("cast_bible_*.json"), reverse=True):
            try:
                candidate = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(candidate, dict) and _cast_bible_matches(candidate, run_id=run_id, sequence_id=sequence_id):
                return candidate
        return None

    def update_character_pose(
        self,
        character_id: str,
        new_pose: dict[str, Any],
        *,
        run_id: str = "",
        sequence_id: str = "",
        name: str = "",
        description: str = "",
        appearance_notes: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """Upsert a single character pose in the latest cast bible."""
        bible = self.load_latest_cast_bible(run_id=run_id, sequence_id=sequence_id)
        if bible is None:
            bible = _new_cast_bible(run_id=run_id, sequence_id=sequence_id)

        characters = bible.setdefault("characters", {})
        sheet = characters.get(character_id)
        if sheet is None:
            sheet = {
                "character_id": character_id,
                "name": name or character_id,
                "description": description,
                "current_pose": {"pose": "standing_neutral", "modifiers": [], "frame_id": None, "last_seen_frame": None, "confidence": 1.0},
                "pose_history": [],
                "frame_poses": {},
                "appearance_notes": {},
            }
            characters[character_id] = sheet

        if name:
            sheet["name"] = name
        if description:
            sheet["description"] = description
        if appearance_notes:
            sheet.setdefault("appearance_notes", {}).update(appearance_notes)

        previous_pose = dict(sheet.get("current_pose") or {})
        if (
            previous_pose.get("pose") != new_pose.get("pose")
            or previous_pose.get("modifiers") != new_pose.get("modifiers")
            or previous_pose.get("frame_id") != new_pose.get("frame_id")
        ):
            if previous_pose.get("frame_id") or previous_pose.get("pose") != "standing_neutral":
                history = sheet.setdefault("pose_history", [])
                history.append(previous_pose)
                sheet["pose_history"] = history[-5:]

        if new_pose.get("frame_id"):
            sheet.setdefault("frame_poses", {})[str(new_pose["frame_id"])] = dict(new_pose)
        sheet["current_pose"] = dict(new_pose)

        bible["version"] = _now_iso()
        if run_id:
            bible["run_id"] = run_id
        if sequence_id:
            bible["sequence_id"] = sequence_id
        self.save_cast_bible(bible, run_id=run_id, sequence_id=sequence_id)
        return bible

    # ------------------------------------------------------------------
    # Overlay support — parallel write safety for swarm agents
    # ------------------------------------------------------------------

    def save_overlay(self, overlay_name: str, data: "NarrativeGraph") -> Path:
        """Save an overlay graph fragment to ``graph/overlay_{name}.json``.

        Parallel swarm agents write to separate overlay files instead of
        clobbering the base graph.  A later ``load_and_merge_overlays()``
        call (or the ``graph_merge_overlays`` skill) folds them back in.
        """
        if not isinstance(data, NarrativeGraph):
            raise TypeError(f"Expected NarrativeGraph, got {type(data).__name__}")

        self.ensure_dirs()
        overlay_path = self.graph_dir / f"overlay_{overlay_name}.json"

        fd, tmp_path = tempfile.mkstemp(
            dir=str(self.graph_dir), suffix=".tmp", prefix=f"overlay_{overlay_name}_"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data.model_dump_json(indent=2))
            os.replace(tmp_path, str(overlay_path))
        except Exception:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
            raise

        return overlay_path

    def list_overlays(self) -> list[Path]:
        """Return paths of all ``overlay_*.json`` files in the graph dir."""
        if not self.graph_dir.exists():
            return []
        return sorted(self.graph_dir.glob("overlay_*.json"))

    def load_and_merge_overlays(self) -> "NarrativeGraph":
        """Load the base graph, merge all overlay files, save, and clean up.

        Overlay graphs contribute **additive** data only — nodes, states,
        and edges present in an overlay but absent from the base are added.
        Existing base data is never removed or overwritten by an overlay.

        Returns the merged graph (also saved to disk).
        """
        graph = self.load()
        overlay_paths = self.list_overlays()
        if not overlay_paths:
            return graph

        for op in overlay_paths:
            raw = json.loads(op.read_text(encoding="utf-8"))
            try:
                overlay = NarrativeGraph.model_validate(raw)
            except ValidationError as exc:
                raise _drift_from_validation_error(
                    exc,
                    schema_class="NarrativeGraph",
                    context=f"GraphStore.load_overlay({op.name})",
                ) from exc
            graph = self._merge_overlay_into(graph, overlay)

        self.save(graph)

        # Clean up overlay files after successful merge
        for op in overlay_paths:
            try:
                op.unlink(missing_ok=True)
            except OSError:
                pass

        return graph

    @staticmethod
    def _merge_overlay_into(base: "NarrativeGraph", overlay: "NarrativeGraph") -> "NarrativeGraph":
        """Merge overlay nodes/states/edges into the base graph additively.

        Dict registries: overlay entries are added if their key is absent in
        the base.  If the key already exists, only EMPTY base fields are filled
        from non-empty overlay fields — populated base data is never
        overwritten or removed (audit G14: this honors the documented
        "additive only" contract; the previous behavior let an overlay replace
        populated base fields).

        Edge list: overlay edges whose canonical key is absent are appended.
        """

        def _is_empty(value) -> bool:
            if value is None:
                return True
            if isinstance(value, str):
                return not value.strip()
            if isinstance(value, (list, dict, set, tuple)):
                return not value
            # Provenance-like payloads count as empty when they carry no
            # source_prose_chunk (default-factory instances).
            if hasattr(value, "source_prose_chunk"):
                return not str(getattr(value, "source_prose_chunk", "") or "").strip()
            return False

        def _merge_dict(base_dict: dict, overlay_dict: dict) -> None:
            """Merge overlay dict into base dict. New keys are added; existing
            keys only have their empty/default fields filled in (non-destructive)."""
            for key, overlay_node in overlay_dict.items():
                if key not in base_dict:
                    base_dict[key] = overlay_node
                    continue
                base_node = base_dict[key]
                overlay_fields = getattr(type(overlay_node), "model_fields", None)
                if not isinstance(overlay_fields, dict) or not hasattr(type(base_node), "model_fields"):
                    # Plain payloads (legacy dialogue dicts, relation lists):
                    # keep the base value unless it is empty.
                    if _is_empty(base_node) and not _is_empty(overlay_node):
                        base_dict[key] = overlay_node
                    continue
                for field_name in overlay_fields:
                    overlay_val = getattr(overlay_node, field_name)
                    # Skip empty/default overlay values
                    if _is_empty(overlay_val):
                        continue
                    # Never overwrite populated base data — fill gaps only.
                    if not _is_empty(getattr(base_node, field_name, None)):
                        continue
                    setattr(base_node, field_name, overlay_val)

        # Node registries (all dict[str, Node])
        _merge_dict(base.cast, overlay.cast)
        _merge_dict(base.locations, overlay.locations)
        _merge_dict(base.sublocations, overlay.sublocations)
        _merge_dict(base.props, overlay.props)
        _merge_dict(base.beats, overlay.beats)
        _merge_dict(base.frames, overlay.frames)
        _merge_dict(base.dialogue, overlay.dialogue)

        # Prompt-node registries — previously dropped entirely (G14).
        _merge_dict(base.cast_prompt_nodes, overlay.cast_prompt_nodes)
        _merge_dict(base.location_prompt_nodes, overlay.location_prompt_nodes)
        _merge_dict(base.prop_prompt_nodes, overlay.prop_prompt_nodes)
        _merge_dict(base.beat_prompt_nodes, overlay.beat_prompt_nodes)
        _merge_dict(base.frame_prompt_nodes, overlay.frame_prompt_nodes)
        _merge_dict(base.video_prompt_nodes, overlay.video_prompt_nodes)

        # Carved inter-cast relations — plain list values, fill-missing only.
        _merge_dict(base.cast_to_cast_relations, overlay.cast_to_cast_relations)

        # Edges — list, keyed by canonical (source, target, edge_type)
        existing_edge_keys = {
            (e.source_id, e.target_id, e.edge_type) for e in base.edges
        }
        for edge in overlay.edges:
            edge_key = (edge.source_id, edge.target_id, edge.edge_type)
            if edge_key not in existing_edge_keys:
                base.edges.append(edge)
                existing_edge_keys.add(edge_key)

        # Ordered sequences — extend with new entries
        base_frame_set = set(base.frame_order)
        for fid in overlay.frame_order:
            if fid not in base_frame_set:
                base.frame_order.append(fid)
                base_frame_set.add(fid)

        base_beat_set = set(base.beat_order)
        for bid in overlay.beat_order:
            if bid not in base_beat_set:
                base.beat_order.append(bid)
                base_beat_set.add(bid)

        base_dialogue_set = set(base.dialogue_order)
        for did in overlay.dialogue_order:
            if did not in base_dialogue_set:
                base.dialogue_order.append(did)
                base_dialogue_set.add(did)

        return base

    @property
    def graph(self) -> NarrativeGraph:
        """Access the in-memory graph, loading from disk if needed."""
        if self._graph is None:
            self._graph = self.load()
        return self._graph
