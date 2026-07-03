"""Canonical structured intake over a finished pipeline project tree.

This is the **single source of truth** for "what did the pipeline do" — it walks
a project directory once and returns a structured :class:`PipelineObservability`
covering every phase (0..7), every input, every API send/receive, every output,
and the inter-phase handoffs. Both report renderers consume this one intake so
they can never drift apart or develop coverage gaps:

  - ``scripts/generate_full_pipeline_outputs_log_report.py`` — the text-only PDF
  - ``scripts/generate_test_report.py``                      — the HTML/Chromium
    ``Test_report`` (thumbnails, strawman graph, per-frame table)

Artifact auto-discovery mirrors the on-disk layout the pipeline writes:

  source_files/onboarding_config.json, pitch.md              (Phase 0 inputs)
  creative_output/{outline_skeleton,manifest}.md, scenes/*   (Phase 1-2 outputs)
  creative_output/room_intent.json, dialogue.json
  graph/narrative_graph.json                                 (Phase 3 output)
  {cast,locations,props}/prompts/*.json                      (Phase 4 outputs)
  {cast/composites,locations/primary,props/generated}/*.png  (reference media)
  frames/prompts/<id>_image.json                             (Phase 4/5 API input)
  frames/composed/<id>_gen.png                               (Phase 5 output)
  video/clips/*.mp4, video/*.mp4                             (Phase 6 output)
  logs/prompts.jsonl                  (every LLM/replicate call: send + receive)
  logs/continuity_contacts.jsonl      (directional engine: engine/llm/fallback)
  logs/pipeline_events.jsonl          (phase-by-phase event timeline)

The prompt-trace / continuity dirs are also discoverable via the standard env
vars (``MORPHEUSWIRE_PROMPT_TRACE_DIR`` / ``MORPHEUSWIRE_CONTINUITY_REPORT_DIR``)
so a live run that writes them elsewhere is still picked up.
"""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# Media file types we treat as "images/clips" when discovering references.
MEDIA_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".mp4", ".mov", ".wav", ".mp3", ".srt", ".vtt",
}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

# The canonical phase list. Every phase appears in the report even when it
# produced no events/artifacts (shown as "no recorded activity") — that is what
# guarantees "no gaps": a silently-skipped phase is visible, not absent. Keys
# match both the ``phase`` field in pipeline_events.jsonl and the ``caller``
# field in prompts.jsonl, so events and API calls attribute cleanly per phase.
CANONICAL_PHASES: tuple[tuple[str, str], ...] = (
    ("phase_0_onboard", "Phase 0 - Onboard"),
    ("phase_1_outline", "Phase 1 - Outline"),
    ("phase_2_writer", "Phase 2 - Writer"),
    ("phase_3_graph", "Phase 3 - Graph"),
    ("phase_4_references", "Phase 4 - References"),
    ("phase_5_frames", "Phase 5 - Frames"),
    ("phase_6_video", "Phase 6 - Video"),
    ("phase_7_export", "Phase 7 - Export"),
)

# Per-phase artifact spec: (human label, relative path or glob). Existence is
# checked on disk so the report shows which inputs were consumed / outputs
# produced regardless of whether the run logged an explicit event for it.
_PHASE_INPUTS: dict[str, list[tuple[str, str]]] = {
    "phase_0_onboard": [
        ("onboarding config", "source_files/onboarding_config.json"),
        ("pitch", "source_files/pitch.md"),
    ],
    "phase_1_outline": [("onboarding config", "source_files/onboarding_config.json")],
    "phase_2_writer": [("outline skeleton", "creative_output/outline_skeleton.md")],
    "phase_3_graph": [
        ("outline skeleton", "creative_output/outline_skeleton.md"),
        ("manifest", "creative_output/manifest.md"),
        ("scenes", "creative_output/scenes/*.md"),
    ],
    "phase_4_references": [("narrative graph", "graph/narrative_graph.json")],
    "phase_5_frames": [("frame image prompts", "frames/prompts/*.json")],
    "phase_6_video": [("composed frames", "frames/composed/*.png")],
    "phase_7_export": [("video clips", "video/clips/*.mp4")],
}
_PHASE_OUTPUTS: dict[str, list[tuple[str, str]]] = {
    "phase_0_onboard": [("project scaffold", "project_manifest.json")],
    "phase_1_outline": [("outline skeleton", "creative_output/outline_skeleton.md")],
    "phase_2_writer": [
        ("manifest", "creative_output/manifest.md"),
        ("scenes", "creative_output/scenes/*.md"),
        ("dialogue", "dialogue.json"),
    ],
    "phase_3_graph": [
        ("narrative graph", "graph/narrative_graph.json"),
        ("room intent", "creative_output/room_intent.json"),
    ],
    "phase_4_references": [
        ("cast prompts", "cast/prompts/*.json"),
        ("location prompts", "locations/prompts/*.json"),
        ("prop prompts", "props/prompts/*.json"),
        ("frame image prompts", "frames/prompts/*.json"),
    ],
    "phase_5_frames": [("composed frames", "frames/composed/*.png")],
    "phase_6_video": [("video clips", "video/clips/*.mp4"), ("video", "video/*.mp4")],
    "phase_7_export": [("final manifest media", "project_manifest.json")],
}


# ── low-level loaders (shared canonical implementations) ─────────────────────

def load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok - a malformed artifact must never crash a report
        return None


def load_jsonl(path: Path | None, *, limit: int = 400) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if path is None or not Path(path).exists():
        return rows
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except Exception:  # noqa: bare-except-ok
                payload = {"message": line}
            if isinstance(payload, dict):
                rows.append(payload)
    except Exception:  # noqa: bare-except-ok
        return rows
    return rows[-limit:]


def load_json_rows(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    payload = load_json(Path(path))
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("events", "logs", "rows", "api_call_logs"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _first_existing(*candidates: Path | None) -> Path | None:
    for candidate in candidates:
        if candidate is not None and Path(candidate).exists():
            return Path(candidate)
    return None


def discover_prompts(project_dir: Path, override: Path | None = None) -> Path | None:
    env = os.getenv("MORPHEUSWIRE_PROMPT_TRACE_DIR", "").strip()
    return _first_existing(
        override,
        (Path(env) / "prompts.jsonl") if env else None,
        project_dir / "logs" / "prompts.jsonl",
        project_dir / "prompts.jsonl",
    )


def discover_contacts(project_dir: Path, override: Path | None = None) -> Path | None:
    env = os.getenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", "").strip()
    return _first_existing(
        override,
        (Path(env) / "continuity_contacts.jsonl") if env else None,
        project_dir / "logs" / "continuity_contacts.jsonl",
        project_dir / "continuity_contacts.jsonl",
    )


def collect_local_events(project_dir: Path) -> list[dict[str, Any]]:
    candidates = [
        project_dir / "logs" / "pipeline_events.jsonl",
        project_dir / "logs" / "events.jsonl",
        project_dir / "logs" / "runtime_events.jsonl",
        project_dir / "logs" / "telemetry" / "events.jsonl",
        project_dir / "logs" / "production_coordinator" / "composition_ledger.jsonl",
    ]
    rows: list[dict[str, Any]] = []
    for path in candidates:
        rows.extend(load_jsonl(path, limit=400))
    rows.sort(key=lambda row: str(row.get("ts") or row.get("timestamp") or row.get("created_at") or ""))
    return rows[-400:]


def collect_log_tails(project_dir: Path, *, max_files: int = 20, tail_bytes: int = 4000) -> list[tuple[str, str]]:
    logs_dir = project_dir / "logs"
    if not logs_dir.exists():
        return []
    tails: list[tuple[str, str]] = []
    for path in sorted(logs_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".log", ".txt", ".stderr", ".stdout"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: bare-except-ok
            continue
        tails.append((path.relative_to(project_dir).as_posix(), text[-tail_bytes:]))
        if len(tails) >= max_files:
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


def collect_media_refs(project_dir: Path, *, limit: int = 500) -> list[str]:
    refs: list[str] = []
    manifest = load_json(project_dir / "project_manifest.json")
    if manifest is not None:
        refs.extend(_manifest_media_refs(manifest))
    for path in sorted(project_dir.rglob("*")):
        if len(refs) >= limit:
            break
        if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES:
            try:
                refs.append(path.relative_to(project_dir).as_posix())
            except Exception:  # noqa: bare-except-ok
                refs.append(str(path))
    seen: set[str] = set()
    unique: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            unique.append(ref)
    return unique[:limit]


def _tod(frame: dict[str, Any]) -> str:
    tod = frame.get("time_of_day")
    if isinstance(tod, dict):
        return str(tod.get("value") or tod.get("label") or "").strip()
    return str(tod or "").strip()


# ── structured views ─────────────────────────────────────────────────────────

@dataclass
class FrameView:
    """A single frame: its graph node fields + the API input that produced it."""

    frame_id: str
    scene_id: str
    sequence_index: int
    time_of_day: str
    camera_facing: str
    location_id: str
    cast_ids: list[str]
    prop_ids: list[str]
    scene_intent: str
    shot_description: str
    action_summary: str
    status: str
    dialogue: list[Any]
    # The frame's API input (frames/prompts/<id>_image.json) — what was *sent*.
    input_prompt: str
    negative_prompt: str
    model: str
    references: list[str]
    params: dict[str, Any]
    # On-disk relative path to the composed (generated) image, if present.
    composed_image_rel: str | None


@dataclass
class PhaseView:
    """Everything attributable to one pipeline phase."""

    key: str
    label: str
    inputs: list[str]          # "<label>: <rel path>(present|absent)"
    outputs: list[str]
    events: list[dict[str, Any]]
    api_calls: list[dict[str, Any]]

    @property
    def active(self) -> bool:
        return bool(self.events or self.api_calls or any("(present" in p for p in self.outputs))


@dataclass
class PipelineObservability:
    project_dir: Path
    project_id: str
    job_key: str
    onboarding: dict[str, Any]
    pitch: str
    manifest_md: str
    room_intent: dict[str, Any]
    dialogue: list[Any]
    graph: dict[str, Any]
    scenes: dict[str, Any]
    edges: list[dict[str, Any]]
    cast: dict[str, Any]
    locations: dict[str, Any]
    props: dict[str, Any]
    frames: list[FrameView]
    phases: list[PhaseView]
    prompt_calls: list[dict[str, Any]]
    contacts: list[dict[str, Any]]
    events: list[dict[str, Any]]
    api_logs: list[dict[str, Any]]
    log_tails: list[tuple[str, str]]
    media_refs: list[str]
    # {"frames": {frame_id: rel_path}, "cast"/"locations"/"props": {id: rel_path}}
    images: dict[str, dict[str, str]] = field(default_factory=dict)
    # Directional-engine per-frame blocking renders: {frame_id: {"topdown": rel,
    # "cam": rel, "renderer": {...}}} from frames/blocking/. The engine's
    # deterministic spatial ops, visualized.
    directional_blocking: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Stage-2 node-REP agent-to-agent coordination: the wave doc (sensitivities
    # one agent raised for another to honor) + the tier-call summary.
    rep_wave: dict[str, Any] = field(default_factory=dict)
    rep_summary: dict[str, Any] = field(default_factory=dict)

    # Drift signal: scenes whose frames disagree on time-of-day.
    @property
    def tod_drift_scenes(self) -> list[str]:
        by_scene: dict[str, set[str]] = defaultdict(set)
        for fr in self.frames:
            by_scene[fr.scene_id].add(fr.time_of_day)
        return sorted(s for s, tods in by_scene.items() if len({t for t in tods if t and t != "-"}) > 1)

    @property
    def contact_source_distribution(self) -> dict[str, Counter]:
        """{contact_point: Counter({source: n})} — the engine/llm/fallback split."""
        out: dict[str, Counter] = defaultdict(Counter)
        for c in self.contacts:
            cp = str(c.get("contact_point") or c.get("checkpoint") or "?")
            src = str(c.get("source") or "?")
            out[cp][src] += 1
        return out

    def summary_counts(self) -> dict[str, Any]:
        """The counts contract shared with the legacy text report."""
        return {
            "event_count": len(self.events),
            "api_call_count": len(self.api_logs),
            "media_reference_count": len(self.media_refs),
            "log_tail_count": len(self.log_tails),
            "frame_count": len(self.frames),
            "directional_contact_count": len(self.contacts),
            "prompt_call_count": len(self.prompt_calls),
            "image_count": sum(len(v) for v in self.images.values()),
            "phase_count": len(self.phases),
        }


# ── builders ─────────────────────────────────────────────────────────────────

def _frame_views(graph: dict[str, Any], project_dir: Path, images: dict[str, dict[str, str]]) -> list[FrameView]:
    frames = graph.get("frames") or {}
    if isinstance(frames, list):
        frames = {f.get("frame_id", str(i)): f for i, f in enumerate(frames)}
    order = [fid for fid in (graph.get("frame_order") or []) if fid in frames]
    order += [fid for fid in frames if fid not in order]

    views: list[FrameView] = []
    for fid in order:
        node = frames.get(fid) or {}
        # The frame's API input prompt lives in frames/prompts/<id>_image.json.
        prompt_doc = load_json(project_dir / "frames" / "prompts" / f"{fid}_image.json") or {}

        composed_rel: str | None = None
        node_path = str(node.get("composed_image_path") or "")
        if node_path and (project_dir / node_path).exists():
            composed_rel = node_path
        elif fid in images.get("frames", {}):
            composed_rel = images["frames"][fid]

        views.append(
            FrameView(
                frame_id=str(fid),
                scene_id=str(node.get("scene_id") or ""),
                sequence_index=int(node.get("sequence_index") or 0),
                time_of_day=_tod(node) or "-",
                camera_facing=str(node.get("camera_facing") or "-"),
                location_id=str(node.get("location_id") or "-"),
                cast_ids=list(node.get("cast_ids") or []),
                prop_ids=list(node.get("prop_ids") or []),
                scene_intent=str(node.get("scene_intent") or ""),
                shot_description=str(node.get("shot_description") or ""),
                action_summary=str(node.get("action_summary") or ""),
                status=str(node.get("status") or "-"),
                dialogue=list(node.get("dialogue") or []),
                input_prompt=str(prompt_doc.get("prompt") or ""),
                negative_prompt=str(prompt_doc.get("negative_prompt") or ""),
                model=str(prompt_doc.get("model") or ""),
                # The exact reference images sent to the image model. The assembled
                # frame prompt stores these under reference_images / ref_images;
                # "references" was the wrong key (always empty) and hid the
                # per-frame INPUT thumbnails — the most important drift evidence.
                references=[
                    str(r) for r in (
                        prompt_doc.get("reference_images")
                        or prompt_doc.get("ref_images")
                        or prompt_doc.get("references")
                        or []
                    )
                ],
                params=dict(prompt_doc.get("params") or {}),
                composed_image_rel=composed_rel,
            )
        )
    return views


def _discover_images(project_dir: Path) -> dict[str, dict[str, str]]:
    """Map each reference/output image to a project-relative path, by kind."""

    def scan(rel_dir: str, strip: tuple[str, ...] = ()) -> dict[str, str]:
        out: dict[str, str] = {}
        base = project_dir / rel_dir
        if not base.exists():
            return out
        for path in sorted(base.glob("*")):
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
                key = path.stem
                for suf in strip:
                    if key.endswith(suf):
                        key = key[: -len(suf)]
                out[key] = path.relative_to(project_dir).as_posix()
        return out

    return {
        "frames": scan("frames/composed", strip=("_gen",)),
        "cast": scan("cast/composites", strip=("_ref",)),
        "cast_variants": scan("cast/variants", strip=()),
        "locations": scan("locations/primary", strip=()),
        # The DISSECTED single-direction cardinal cells (loc_<id>_<dir>.png) — the
        # per-direction background each frame actually receives. Surfaced so the
        # report proves the grid was split into independent files, not reused whole.
        "location_variants": scan("locations/variants", strip=()),
        "props": scan("props/generated", strip=()),
        "prop_variants": scan("props/variants", strip=()),
    }


def _discover_directional_blocking(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Per-frame directional-engine blocking renders from frames/blocking/.

    The engine writes a top-down schematic and a camera-POV render per frame
    (``<fid>_topdown.png`` / ``<fid>_cam.png``) plus a ``<fid>.renderers.json``
    saying whether each view is a real 3D ``capture`` or the ``svg`` raster
    fallback. Returns ``{frame_id: {"topdown": rel|None, "cam": rel|None,
    "renderer": {...}}}`` so the report can show the engine's spatial ops.
    """
    out: dict[str, dict[str, Any]] = {}
    base = project_dir / "frames" / "blocking"
    if not base.exists():
        return out
    for path in sorted(base.glob("*_topdown.png")):
        fid = path.name[: -len("_topdown.png")]
        out.setdefault(fid, {})["topdown"] = path.relative_to(project_dir).as_posix()
    for path in sorted(base.glob("*_cam.png")):
        fid = path.name[: -len("_cam.png")]
        out.setdefault(fid, {})["cam"] = path.relative_to(project_dir).as_posix()
    for path in sorted(base.glob("*.renderers.json")):
        fid = path.name[: -len(".renderers.json")]
        renderer = load_json(path)
        if isinstance(renderer, dict):
            out.setdefault(fid, {})["renderer"] = renderer
    return out


def _phase_views(
    project_dir: Path,
    events: list[dict[str, Any]],
    prompt_calls: list[dict[str, Any]],
) -> list[PhaseView]:
    def _match(value: str, key: str) -> bool:
        value = (value or "").strip().lower()
        return value == key or value.startswith(key) or key in value

    def _artifacts(spec: list[tuple[str, str]]) -> list[str]:
        out: list[str] = []
        for label, rel in spec:
            if "*" in rel:
                parent = (project_dir / rel).parent
                hits = sorted(parent.glob(Path(rel).name)) if parent.exists() else []
                tag = f"present x{len(hits)}" if hits else "absent"
            else:
                tag = "present" if (project_dir / rel).exists() else "absent"
            out.append(f"{label}: {rel} ({tag})")
        return out

    views: list[PhaseView] = []
    for key, label in CANONICAL_PHASES:
        ph_events = [e for e in events if _match(str(e.get("phase") or e.get("active_phase") or ""), key)]
        ph_calls = [c for c in prompt_calls if _match(str(c.get("caller") or ""), key)]
        views.append(
            PhaseView(
                key=key,
                label=label,
                inputs=_artifacts(_PHASE_INPUTS.get(key, [])),
                outputs=_artifacts(_PHASE_OUTPUTS.get(key, [])),
                events=ph_events,
                api_calls=ph_calls,
            )
        )
    return views


def collect_observability(
    *,
    project_dir: Path,
    project_id: str = "",
    job_key: str = "",
    events_json: Path | None = None,
    api_logs_json: Path | None = None,
    subprocess_log: Path | None = None,
    prompts_jsonl: Path | None = None,
    continuity_jsonl: Path | None = None,
    prompt_limit: int = 400,
    contact_limit: int = 1000,
    media_limit: int = 500,
) -> PipelineObservability:
    """Walk ``project_dir`` once and return the full structured observability."""

    project_dir = Path(project_dir)

    graph = load_json(project_dir / "graph" / "narrative_graph.json") or {}
    images = _discover_images(project_dir)
    frames = _frame_views(graph, project_dir, images) if graph else []
    directional_blocking = _discover_directional_blocking(project_dir)
    # Stage-2 node-REP agent-to-agent coordination wave + tier-call summary.
    rep_wave = load_json(project_dir / "creative_output" / "phase2_node_rep_wave.json") or {}
    rep_summary = load_json(project_dir / "creative_output" / "phase2_node_rep_summary.json") or {}

    events = load_json_rows(events_json) or collect_local_events(project_dir)
    api_logs = load_json_rows(api_logs_json)
    prompt_calls = load_jsonl(discover_prompts(project_dir, prompts_jsonl), limit=prompt_limit)
    contacts = load_jsonl(discover_contacts(project_dir, continuity_jsonl), limit=contact_limit)

    media_refs = collect_media_refs(project_dir, limit=media_limit)
    log_tails = collect_log_tails(project_dir)
    if subprocess_log and Path(subprocess_log).exists():
        log_tails.insert(
            0,
            (Path(subprocess_log).name, Path(subprocess_log).read_text(encoding="utf-8", errors="replace")[-6000:]),
        )

    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json") or {}
    pitch_path = project_dir / "source_files" / "pitch.md"
    pitch = pitch_path.read_text(encoding="utf-8", errors="replace") if pitch_path.exists() else ""
    manifest_path = project_dir / "creative_output" / "manifest.md"
    manifest_md = manifest_path.read_text(encoding="utf-8", errors="replace") if manifest_path.exists() else ""
    room_intent = load_json(project_dir / "creative_output" / "room_intent.json") or {}
    dialogue_doc = load_json(project_dir / "dialogue.json")
    dialogue = dialogue_doc if isinstance(dialogue_doc, list) else []

    return PipelineObservability(
        project_dir=project_dir,
        project_id=project_id or project_dir.name,
        job_key=job_key or "-",
        onboarding=onboarding,
        pitch=pitch,
        manifest_md=manifest_md,
        room_intent=room_intent,
        dialogue=dialogue,
        graph=graph,
        scenes=graph.get("scenes") or graph.get("beats") or {},
        edges=[e for e in (graph.get("edges") or []) if isinstance(e, dict)],
        cast=graph.get("cast") or {},
        locations=graph.get("locations") or {},
        props=graph.get("props") or {},
        frames=frames,
        phases=_phase_views(project_dir, events, prompt_calls),
        prompt_calls=prompt_calls,
        contacts=contacts,
        events=events,
        api_logs=api_logs,
        log_tails=log_tails,
        media_refs=media_refs,
        images=images,
        directional_blocking=directional_blocking,
        rep_wave=rep_wave if isinstance(rep_wave, dict) else {},
        rep_summary=rep_summary if isinstance(rep_summary, dict) else {},
    )


__all__ = [
    "PipelineObservability",
    "FrameView",
    "PhaseView",
    "CANONICAL_PHASES",
    "MEDIA_SUFFIXES",
    "IMAGE_SUFFIXES",
    "collect_observability",
    "load_json",
    "load_jsonl",
    "load_json_rows",
    "discover_prompts",
    "discover_contacts",
    "collect_local_events",
    "collect_log_tails",
    "collect_media_refs",
]
