"""Deterministic fixture engine for story-atom unit/integration tests.

:class:`FixtureStoryAtomEngine` implements the same
:class:`~pipeline.storyatom.adapter.StoryAtomEngine` contract by copying a
repository-owned sandbox fixture into place — no subprocess, no network, no
credentials. Live CLI runs always use :class:`SubprocessStoryAtomEngine`.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from pipeline.storyatom.adapter import (
    STAGE1_PHASES,
    STAGE1_WAVES,
    STAGE3_PHASES,
    STAGE3_WAVES,
    STAGE4_PHASES,
    STAGE4_WAVES,
    STAGE_VIDEO_WAVES,
    StoryAtomEngine,
    StoryAtomRunResult,
    intake_complete,
    project_scope,
)
from pipeline.storyatom.packages.hashes import canonical_dumps, digest_text


# Fixture still ships v1-shaped graph JSON; wave ids map onto those files so
# unit tests stay offline while the live vendor is wave-native.
_PHASE_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "world": ("graph/world.json",),
    "story": ("graph/story.json",),
    "enrich": ("graph/entities.json",),
    "scenes": ("graph/scenes.json",),
    "beats": ("graph/beats.json",),
    "frames": ("graph/frames.json",),
    # v1.5 wave ids → same fixture files
    "1": ("graph/world.json", "graph/story.json"),
    "2": ("graph/entities.json",),
    "2.2": (),
    "2.5": (),
    "2.7": (),
    "3": (),
    "3.2": (),
    "3.4": (),
    "3.5": (),
    "4": ("graph/scenes.json",),
    "5": ("graph/beats.json",),
    "6": ("graph/frames.json",),
    "7": (),
    "8": (),
    "9": (),
}

_INTAKE_ARTIFACTS: tuple[str, ...] = (
    "intake/manifest.json",
    "source/source_grid.json",
    "source/source_grid.txt",
    "source/grid.json",
    "source/grid.txt",
)

# Minimal single-page PDF so wiki harvesting is exercised without shipping
# binary fixture bytes.
_STUB_WIKI_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"trailer<</Size 4/Root 1 0 R>>\n"
    b"%%EOF\n"
)


def default_fixture_sandbox() -> Path:
    """The checked-in minimal sandbox fixture modeled on a real project."""
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / "tests" / "fixtures" / "storyatom_sandbox" / "blue-door-fixture"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fixture_authoring_revision(payload: dict) -> str:
    authored = dict(payload)
    authored.pop("authoring_revision", None)
    return "sha256:" + digest_text(canonical_dumps(authored))


@dataclass
class FixtureStoryAtomEngine(StoryAtomEngine):
    """Copy the fixture sandbox instead of spawning the vendor."""

    fixture_dir: Path = field(default_factory=default_fixture_sandbox)

    def current_authoring_revision(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        scope: str = "",
    ) -> str:
        graph = Path(sandbox_root).resolve() / project_id / "graph"
        candidates = [
            graph / f"generation_packages.{scope}.json" if scope else graph / "generation_packages.json",
            graph / "generation_packages.json",
        ]
        for path in candidates:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                return str(payload.get("authoring_revision") or "").strip() or _fixture_authoring_revision(payload)
        raise RuntimeError("fixture Story Atom project has not written generation packages")

    def _copy(self, sandbox_dir: Path, relatives: Sequence[str]) -> None:
        for relative in relatives:
            source = Path(self.fixture_dir) / relative
            if not source.is_file():
                continue
            target = sandbox_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

    def _write_status(
        self,
        sandbox_dir: Path,
        project_id: str,
        *,
        status: str,
        phase: str,
        progress_pct: int,
        name: str = "",
        freedom: str = "",
        scope: str = "",
    ) -> None:
        status_path = sandbox_dir / "status.json"
        try:
            payload = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = json.loads(
                (Path(self.fixture_dir) / "status.json").read_text(encoding="utf-8")
            ) if (Path(self.fixture_dir) / "status.json").is_file() else {}
        payload.update(
            {
                "project_id": project_id,
                "status": status,
                "phase": phase,
                "progress_pct": progress_pct,
                "updated_at": _utc_now(),
                "error": None,
            }
        )
        if name:
            payload["name"] = name
        if freedom:
            payload["creative_freedom"] = freedom
        if scope:
            payload["scope"] = scope
        payload.setdefault("created_at", _utc_now())
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def _result(
        self,
        sandbox_dir: Path,
        project_id: str,
        *,
        phases: tuple[str, ...] = (),
        ok: bool = True,
        stderr: str = "",
        wiki_pdf: Path | None = None,
    ) -> StoryAtomRunResult:
        return StoryAtomRunResult(
            ok=ok,
            returncode=0 if ok else 2,
            phases=phases,
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=f"Fixture sandbox: {sandbox_dir}",
            stderr_tail=stderr,
            wiki_pdf=wiki_pdf,
        )

    def intake(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        name: str,
        files: Sequence[Path],
        freedom: str = "",
        scope: str = "",
        frame_budget: int | None = None,
        expand_prompt: bool = False,
    ) -> StoryAtomRunResult:
        sandbox_dir = Path(sandbox_root).resolve() / project_id
        self._copy(sandbox_dir, _INTAKE_ARTIFACTS)
        # Live Story Atom persists its authored graph in store.db.  The fixture
        # does not need SQLite semantics, but it must model the existence of the
        # resumable checkpoint so stage-boundary guards exercise the same
        # contract as production.
        (sandbox_dir / "store.db").write_bytes(b"fixture-storyatom-checkpoint")
        self._write_status(
            sandbox_dir,
            project_id,
            status="ingested",
            phase="ingest",
            progress_pct=8,
            name=name,
            freedom=freedom,
            scope=scope,
        )
        return self._result(sandbox_dir, project_id)

    def run_waves(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        waves: Sequence[str],
        frame_budget: int | None = None,
        scope: str | None = None,
    ) -> StoryAtomRunResult:
        sandbox_dir = Path(sandbox_root).resolve() / project_id
        # Pending Morpheus story edits land in the store before any wave
        # (ADR-010), exactly where the subprocess engine drains them.
        self.drain_story_asks(sandbox_root=Path(sandbox_root), project_id=project_id)
        if not intake_complete(sandbox_dir):
            return self._result(
                sandbox_dir,
                project_id,
                phases=tuple(waves),
                ok=False,
                stderr="intake has not happened for this project (source grid missing)",
            )
        # frame_budget accepted for StoryAtomEngine API parity (fixture ignores).
        _ = frame_budget
        for wave in waves:
            self._copy(sandbox_dir, _PHASE_ARTIFACTS.get(str(wave), ()))
        last = list(waves)[-1] if waves else "1"
        # Any successful scope-specific bundle (comic 7+8, trailer 4, …) is complete.
        wave_set = {str(w) for w in waves}
        complete = bool(wave_set) and (
            wave_set >= set(STAGE1_WAVES)
            or wave_set >= set(STAGE3_WAVES)
            or wave_set >= set(STAGE4_WAVES)
            or "8" in wave_set  # package ends stage 4 for every scope
            or wave_set >= {"4", "5"}  # film / comic stage 3
            or wave_set == {"4"}  # trailer stage 3
            or wave_set == {"5"}  # beats alone, for a resumed stage 3
            or wave_set >= {"6", "7", "8"}
            or wave_set >= {"7", "8"}
            or wave_set >= set(STAGE_VIDEO_WAVES)
        )
        self._write_status(
            sandbox_dir,
            project_id,
            status="completed" if complete else "running",
            phase=str(last),
            progress_pct=90 if complete else 55,
        )
        self._write_fixture_usage(sandbox_dir, phases=tuple(str(w) for w in waves))
        if "8" in {str(wave) for wave in waves}:
            self.package(sandbox_root=sandbox_root, project_id=project_id)
        return self._result(sandbox_dir, project_id, phases=tuple(waves))

    def run_phases(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        phases: Sequence[str],
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        return self.run_waves(
            sandbox_root=sandbox_root,
            project_id=project_id,
            waves=phases,
            frame_budget=frame_budget,
        )

    def _write_fixture_usage(self, sandbox_dir: Path, *, phases: tuple[str, ...]) -> None:
        """Deterministic usage.json so observability harvest is exercised in unit tests."""

        role_by_phase = {
            "world": "WORLD",
            "story": "STORY",
            "enrich": "CAST_ENRICH:cast_fixture",
            "scenes": "SCENE:section_scenes",
            "beats": "BEAT:scene_1",
            "frames": "FRAME:beat_1",
            # v1.5 wave ids — harvest filters look for beat/frame substrings
            "1": "WORLD",
            "2": "CAST_ENRICH:cast_fixture",
            "4": "SCENE:section_scenes",
            "5": "BEAT:scene_1",
            "6": "FRAME:beat_1",
        }
        calls: list[dict] = []
        for index, phase in enumerate(phases):
            role = role_by_phase.get(phase, f"STORYATOM:{phase}")
            calls.append(
                {
                    "role": role,
                    "provider": "fixture",
                    "model": "deterministic-storyatom",
                    "input_tokens": 100 + index,
                    "output_tokens": 50 + index,
                    "total_tokens": 150 + 2 * index,
                    "cache_hit_tokens": 0,
                    "reasoning_tokens": 0,
                    "total_cost_usd": 0.001 * (index + 1),
                    "currency": "USD",
                    "response_id": f"fixture-{phase}-{index}",
                }
            )
        payload = {
            "format": "storyatom.usage/v3",
            "updated_at": _utc_now(),
            "calls": calls,
            "totals": {
                "calls": len(calls),
                "input_tokens": sum(item["input_tokens"] for item in calls),
                "output_tokens": sum(item["output_tokens"] for item in calls),
                "total_tokens": sum(item["total_tokens"] for item in calls),
                "total_cost_usd": sum(item["total_cost_usd"] for item in calls),
                "currency": "USD",
            },
        }
        path = sandbox_dir / "usage.json"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def apply_patchset(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        ask_id: str,
        approved_by: str,
    ) -> StoryAtomRunResult:
        """The fixture has no store; the vendor's apply is mirrored onto the graph JSON.

        Writes the ask's fields onto the projection node and records the
        approval under ``locked`` the way the store would, so a test can assert
        the same facts a live apply leaves behind.
        """
        from pipeline.storyatom.story_patch import load_ask

        sandbox_dir = Path(sandbox_root).resolve() / project_id
        ask_path = sandbox_dir / "asks" / f"{ask_id}.json"
        if not ask_path.is_file():
            return self._result(sandbox_dir, project_id, phases=("apply",), ok=False, stderr=f"No patch set `{ask_id}`")
        ask = load_ask(ask_path)
        graph_path = sandbox_dir / "graph" / "project_graph.json"
        try:
            payload = json.loads(graph_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return self._result(sandbox_dir, project_id, phases=("apply",), ok=False, stderr=f"graph unreadable: {exc}")
        by_cid = {str(node.get("cid") or ""): node for node in payload.get("nodes") or [] if isinstance(node, dict)}
        for patch in ask.patches:
            node = by_cid.get(patch.cid)
            if node is None:
                return self._result(sandbox_dir, project_id, phases=("apply",), ok=False, stderr=f"no node {patch.cid}")
            fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
            fields[patch.field] = patch.after
            node["fields"] = fields
            locked = list(node.get("locked") or [])
            if patch.field not in locked:
                locked.append(patch.field)
            node["locked"] = locked
            node["locked_by"] = approved_by if ":" in approved_by else f"human:{approved_by}"
        graph_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self._result(sandbox_dir, project_id, phases=("apply",), ok=True)

    def package(self, *, sandbox_root: Path, project_id: str, scope: str | None = None) -> StoryAtomRunResult:
        sandbox_dir = Path(sandbox_root).resolve() / project_id
        graph_dir = sandbox_dir / "graph"
        nodes: list[dict[str, str]] = []
        try:
            status = json.loads((sandbox_dir / "status.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            status = {}
        scope = project_scope(sandbox_dir.parents[1])
        phase = str(status.get("phase") or "") if isinstance(status, dict) else ""
        try:
            scenes = json.loads((graph_dir / "scenes.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            scenes = {}
        for scene in scenes.get("scenes", []) if isinstance(scenes, dict) else []:
            if isinstance(scene, dict) and scene.get("id"):
                nodes.append({"cid": str(scene["id"]), "type": "scene"})
        try:
            beats = json.loads((graph_dir / "beats.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            beats = {}
        by_scene = beats.get("by_scene") if isinstance(beats, dict) else {}
        for group in by_scene.values() if isinstance(by_scene, dict) else []:
            for beat in group.get("beats", []) if isinstance(group, dict) else []:
                if isinstance(beat, dict) and beat.get("id"):
                    nodes.append({"cid": str(beat["id"]), "type": "beat"})
        if scope == "trailer" and phase == "4":
            nodes.append({"cid": "cut_0001", "type": "cut"})
        if scope == "comic" and phase == "5":
            nodes.extend(
                [
                    {"cid": "page_0001", "type": "page"},
                    {"cid": "panel_0001", "type": "panel"},
                ]
            )
        try:
            story = json.loads((graph_dir / "story.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            story = {}
        narratives = story.get("narratives") if isinstance(story, dict) else []
        for index, narrative in enumerate(narratives or [], start=1):
            if not isinstance(narrative, dict):
                continue
            moment_id = str(narrative.get("id") or f"chr_{index:04d}").strip()
            if not moment_id.startswith("chr_"):
                moment_id = f"chr_{moment_id}"
            nodes.append({"cid": moment_id, "type": "chrono"})
        try:
            entities = json.loads((graph_dir / "entities.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            entities = {}
        for cast_id in (entities.get("cast") or {}) if isinstance(entities, dict) else {}:
            nodes.append({"cid": str(cast_id), "type": "cast"})
        for loc_id in (entities.get("locations") or {}) if isinstance(entities, dict) else {}:
            nodes.append({"cid": str(loc_id), "type": "location"})
        for prop_id in (entities.get("props") or {}) if isinstance(entities, dict) else {}:
            nodes.append({"cid": str(prop_id), "type": "prop"})
        try:
            frames = json.loads((graph_dir / "frames.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            frames = {}
        frame_rows = frames.get("frames") if isinstance(frames, dict) else []
        packages: list[dict] = []
        used_frame_ids: set[str] = set()
        for index, frame in enumerate(frame_rows or [], start=1):
            if not isinstance(frame, dict):
                continue
            frame_id = str(frame.get("event_id") or f"frame_scene_{index:04d}")
            if not frame_id.startswith("frame_"):
                frame_id = f"frame_{frame_id}"
            if frame_id in used_frame_ids:
                frame_id = f"{frame_id}_{index:04d}"
            used_frame_ids.add(frame_id)
            prompt = str(frame.get("shot_description") or "").strip()
            nodes.append({"cid": frame_id, "type": "frame"})
            nodes.append({"cid": f"image_{frame_id}", "type": "image", "prompt": prompt or "fixture"})
            packages.append(
                {
                    "package_kind": "frame",
                    "sequence": index,
                    "frame_id": frame_id,
                    "container_id": str(frame.get("parent_scene_id") or ""),
                    "beat_id": str(frame.get("parent_beat_id") or ""),
                    "prompt": prompt or None,
                    "provider_ready": bool(prompt),
                    "reference_bindings": {
                        "cast": [],
                        "presence": [],
                        "props": [],
                        "places": [],
                        "carried": [],
                    },
                }
            )
        for cast_id, cast in ((entities.get("cast") or {}) if isinstance(entities, dict) else {}).items():
            if not isinstance(cast, dict):
                continue
            packages.append(
                {
                    "package_kind": "cast_base",
                    "package_id": f"pkg_{cast_id}",
                    "cast_id": str(cast_id),
                    "source_mode": "generated",
                    "primary_age_id": "",
                    "construction": {"label": str(cast_id)},
                    "provider_ready": True,
                    "reference_assets": [],
                }
            )
        video_authored = phase == STAGE_VIDEO_WAVES[-1]
        if not video_authored:
            try:
                prior_handoff = json.loads(
                    (graph_dir / "generation_packages.json").read_text(
                        encoding="utf-8"
                    )
                )
            except (OSError, json.JSONDecodeError):
                prior_handoff = {}
            video_authored = any(
                isinstance(item, dict)
                and item.get("schema") == "storyatom.video_generation.v2"
                for item in (
                    prior_handoff.get("packages", [])
                    if isinstance(prior_handoff, dict)
                    else []
                )
            )
        if video_authored:
            frame_packages = [
                item for item in packages if item.get("package_kind") == "frame"
            ]
            for index, frame_package in enumerate(frame_packages, start=1):
                frame_id = str(frame_package.get("frame_id") or "")
                if not frame_id:
                    continue
                clip_id = frame_id.replace("frame_", "clip_", 1)
                packages.append(
                    {
                        "schema": "storyatom.video_generation.v2",
                        "package_kind": "clip",
                        "package_id": clip_id,
                        "clip_id": clip_id,
                        "sequence": index,
                        "frames": [
                            {
                                "frame_id": frame_id,
                                "role": "opening_anchor",
                                "order": 1,
                            }
                        ],
                        "frames_consumed": [frame_id],
                        "duration_s": 4,
                        "voices": [],
                        "acting": {"dialogue": []},
                        "motion": {
                            "direction": "Hold the fixture composition with natural motion.",
                            "timeline": [],
                        },
                        "extension": {
                            "budget_s": 0,
                            "dialogue": [],
                            "motion_direction": "",
                            "timeline": [],
                        },
                        "references": {
                            "required": [
                                {
                                    "reference_id": frame_id,
                                    "role": "opening_anchor",
                                    "required": True,
                                }
                            ],
                            "optional": [],
                        },
                        "tail_state": {},
                        "provider_ready": True,
                    }
                )
        graph_dir.mkdir(parents=True, exist_ok=True)
        (graph_dir / "project_graph.json").write_text(
            json.dumps({"format": "storyatom.graph/v1.5", "nodes": nodes}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        if packages:
            handoff = {
                "format": "storyatom.generation_packages.v1",
                "scope": scope,
                "families": sorted({str(item.get("package_kind") or "").split("_")[0] for item in packages}),
                "package_count": len(packages),
                "packages": packages,
                "gaps": [],
            }
            handoff["authoring_revision"] = _fixture_authoring_revision(handoff)
            (graph_dir / "generation_packages.json").write_text(
                json.dumps(handoff, indent=2)
                + "\n",
                encoding="utf-8",
            )
        wiki_path = sandbox_dir / "wiki" / "project_wiki.pdf"
        wiki_path.parent.mkdir(parents=True, exist_ok=True)
        if not wiki_path.is_file():
            wiki_path.write_bytes(_STUB_WIKI_PDF)
        self._write_status(
            sandbox_dir, project_id, status="completed", phase="package", progress_pct=100
        )
        return self._result(
            sandbox_dir, project_id, phases=("package",), wiki_pdf=wiki_path
        )


__all__ = ["FixtureStoryAtomEngine", "default_fixture_sandbox"]
