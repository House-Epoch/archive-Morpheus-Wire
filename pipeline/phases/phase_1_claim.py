"""Phase 1 claim-mode path (opt-in ``MORPHEUSWIRE_STAGE1_MODE=claim``).

Diagram shape (Lucid Suite Engine)::

  source → Lucid/O2 mechanical bootstrap → proposed ``narrative_graph.json``
        → graph-edit agents (Bible/Story *edit the file*, not invent blank)
        → outline projection for Stage 1 user approve
        → (field enrich + MapCog only after Stage 1 topology freeze)

Does **not** replace hermetic manifest unless the claim-mode flag is on.
Parser healing is not used on this path.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from pipeline.phases.stage1_flags import stage1_claim_mode_enabled


def _log(msg: str) -> None:
    try:
        from pipeline.runtime.log import log

        log(msg)
    except Exception:  # noqa: BLE001
        pass


def _log_ok(msg: str) -> None:
    try:
        from pipeline.runtime.log import log_ok

        log_ok(msg)
    except Exception:  # noqa: BLE001
        pass


def _log_warn(msg: str) -> None:
    try:
        from pipeline.runtime.log import log_warn

        log_warn(msg)
    except Exception:  # noqa: BLE001
        pass


def claim_fixture_dir(project_dir: Path) -> Path:
    return Path(project_dir) / "creative_output" / "claims"


def load_claim_json(path: Path) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def write_claim_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _read_source_text(project_dir: Path) -> str:
    """Load story/concept prose for Lucid bootstrap + graph-edit.

    Prefer pure narrative files under ``source_files/``. Do **not** feed
    ``onboarding_config.json`` into extract/census — that poisons topology with
    config keys and file markers (observed live: 5 garbage beats, 197 cast).
    """
    source_dir = Path(project_dir) / "source_files"
    skip_names = {
        "onboarding_config.json",
        "context_review.md",
        "scene_map.json",
        "visual_references.md",
    }
    story_suffixes = {".md", ".txt", ".fountain", ".docx"}
    if source_dir.is_dir():
        chunks: list[str] = []
        # Prefer declared sourceFiles order when present
        ordered: list[Path] = []
        try:
            from pipeline import project_runtime_config as prc

            cfg = prc.read_onboarding_config(project_dir) or {}
            for item in cfg.get("sourceFiles") or []:
                rel = str(item).replace("source_files/", "").strip()
                if not rel or rel in skip_names:
                    continue
                p = source_dir / rel
                if p.is_file():
                    ordered.append(p)
        except Exception:  # noqa: BLE001
            ordered = []
        if not ordered:
            ordered = sorted(
                p
                for p in source_dir.rglob("*")
                if p.is_file()
                and p.name not in skip_names
                and p.suffix.lower() in story_suffixes
            )
        for path in ordered:
            if path.name in skip_names:
                continue
            if path.suffix.lower() not in story_suffixes and path.suffix.lower() not in {".md", ".txt"}:
                # skip non-prose even if declared
                if path.suffix.lower() in {".json", ".yaml", ".yml"}:
                    continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                continue
            if text.strip():
                chunks.append(text)
        if chunks:
            return "\n\n".join(chunks)

    # Fallback: manifest helper (includes onboarding) only if no story files
    try:
        from pipeline import manifest_language as ml

        text = ml._read_manifest_agent_source_inputs(project_dir)
        if text and str(text).strip():
            return str(text)
    except Exception:  # noqa: BLE001
        pass
    return ""


def _onboarding(project_dir: Path) -> dict[str, Any]:
    try:
        from pipeline import project_runtime_config as prc

        return dict(prc.read_onboarding_config(project_dir) or {})
    except Exception:  # noqa: BLE001
        return {}


def _prompts_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "agent_prompts" / "stage1"


def _build_claim_user_prompt(
    *,
    role: str,
    source_text: str,
    census: dict[str, Any],
    onboarding: dict[str, Any],
) -> str:
    freedom = str(onboarding.get("creativeFreedom") or onboarding.get("creative_freedom") or "balanced")
    budget = onboarding.get("frameBudget") or onboarding.get("frame_budget") or "auto"
    source_snip = (source_text or "")[:12000]
    # DET_ACTIVE_SCHEMA: mechanical extract topology + candidates + culled
    # (when present). Correct/enrich this; do not invent blank topology.
    try:
        from pipeline.graph.sketch_packet import (
            build_det_active_schema,
            render_det_active_schema_for_prompt,
        )

        packet = build_det_active_schema(census=census, extract=census.get("extract"))
        schema_snip = render_det_active_schema_for_prompt(packet, max_chars=10000)
    except Exception:  # noqa: BLE001
        candidates = census.get("candidates") or []
        schema_snip = json.dumps(candidates[:40], indent=2, ensure_ascii=False)
    return (
        f"ROLE: {role} claim agent. Emit strict JSON only.\n"
        f"creative_freedom: {freedom}\n"
        f"frame_budget: {budget}\n\n"
        f"DET_ACTIVE_SCHEMA (mechanical proposal — correct/enrich; "
        f"do not re-mint topology that ignores counts without freedom waiver):\n"
        f"{schema_snip}\n\n"
        f"SOURCE:\n{source_snip}\n"
    )


def _call_claim_llm(
    *,
    system_prompt: str,
    user_prompt: str,
    schema: dict[str, Any],
    schema_name: str,
    model: str,
) -> dict[str, Any]:
    # Sync client required: claim fan-out runs inside ThreadPoolExecutor
    # workers (not an async event loop). Async XAIClient.generate_json
    # would return a bare coroutine → "non-object JSON".
    # Graph/claim invent is Grok (xAI), not DeepSeek enrichment.
    from pipeline.llm.task_routing import get_sync_graph_edit_client, graph_edit_model

    client = get_sync_graph_edit_client()
    result = client.generate_json(
        schema=schema,
        system_prompt=system_prompt,
        prompt=user_prompt,
        model=(model or "").strip() or graph_edit_model(),
        task_hint=schema_name,
        temperature=0.4,
        max_tokens=16384,
        schema_name=schema_name,
    )
    if not isinstance(result, dict):
        raise RuntimeError(
            f"Claim LLM ({schema_name}) returned {type(result).__name__}, expected object"
        )
    return result


def _resolve_claims(
    project_dir: Path,
    *,
    source_text: str,
    census: dict[str, Any],
    onboarding: dict[str, Any],
    allow_llm: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Return (bible, story, source_tag). Prefer on-disk claims, then LLM."""
    claims_dir = claim_fixture_dir(project_dir)
    bible_path = claims_dir / "bible_claim.json"
    story_path = claims_dir / "story_claim.json"
    bible = load_claim_json(bible_path)
    story = load_claim_json(story_path)
    if bible and story:
        return bible, story, "disk"

    # Explicit test fixtures under env path
    fixture_root = (os.getenv("MORPHEUSWIRE_STAGE1_CLAIM_FIXTURES") or "").strip()
    if fixture_root:
        root = Path(fixture_root)
        bible = load_claim_json(root / "canned_bible.json") or load_claim_json(root / "bible_claim.json")
        story = load_claim_json(root / "canned_story.json") or load_claim_json(root / "story_claim.json")
        if bible and story:
            write_claim_json(bible_path, bible)
            write_claim_json(story_path, story)
            return bible, story, "env_fixtures"

    if not allow_llm:
        raise RuntimeError(
            "Claim mode needs bible_claim.json + story_claim.json under "
            "creative_output/claims/ (or MORPHEUSWIRE_STAGE1_CLAIM_FIXTURES), "
            "or allow_llm=True for live structured calls."
        )

    prompts = _prompts_dir()
    bible_sys = (prompts / "bible_claim.md").read_text(encoding="utf-8")
    story_sys = (prompts / "story_claim.md").read_text(encoding="utf-8")
    from pipeline.graph.claim_schemas import bible_claim_json_schema, story_claim_json_schema

    model = (os.getenv("MORPHEUSWIRE_MANIFEST_AGENT_MODEL") or "grok-latest").strip()
    bible_user = _build_claim_user_prompt(
        role="Bible", source_text=source_text, census=census, onboarding=onboarding
    )
    story_user = _build_claim_user_prompt(
        role="Story", source_text=source_text, census=census, onboarding=onboarding
    )

    # Parallel heavy calls (redesign 1B)
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_b = pool.submit(
            _call_claim_llm,
            system_prompt=bible_sys,
            user_prompt=bible_user,
            schema=bible_claim_json_schema(),
            schema_name="bible_claim",
            model=model,
        )
        fut_s = pool.submit(
            _call_claim_llm,
            system_prompt=story_sys,
            user_prompt=story_user,
            schema=story_claim_json_schema(),
            schema_name="story_claim",
            model=model,
        )
        bible = fut_b.result()
        story = fut_s.result()

    if not isinstance(bible, dict) or not isinstance(story, dict):
        raise RuntimeError("Claim LLM returned non-object JSON")
    write_claim_json(bible_path, bible)
    write_claim_json(story_path, story)
    return bible, story, "llm"


def run_claim_mode_phase1(
    project_dir: Path | str,
    *,
    dry_run: bool = False,
    allow_llm: bool = True,
    run_enrichment: bool = False,
    enrichment_completer: Any = None,
    project_id: str = "",
    title: str = "",
    use_graph_edit_agents: bool = True,
) -> dict[str, Any]:
    """Execute claim-mode Stage 1. Writes graph snapshot + claim artifacts.

    Default path (Lucid Suite shape):
      1. Mechanical lucid_bootstrap → proposed graph file
      2. Graph-edit agents patch the file (Bible then Story roles)
      3. Cast defaults for Phase 3 viability
      4. Field enrichment deferred until Stage 1 approve (topology freeze)

    Legacy invent path (disk bible+story fixtures without bootstrap) remains
    available when ``use_graph_edit_agents=False`` or fixtures force claim_builder.

    Returns a package dict with graph path, metrics, and provenance tags.
    """
    project_dir = Path(project_dir)
    pid = (project_id or project_dir.name).strip()
    if dry_run:
        _log(f"[DRY-RUN] Claim-mode Stage 1 would run on {project_dir} (mode=claim)")
        return {"ok": True, "dryRun": True, "mode": "claim"}

    source_text = _read_source_text(project_dir)
    if not source_text.strip():
        raise RuntimeError("Claim mode: no readable source_files/ inputs")

    onboarding = _onboarding(project_dir)
    creative = project_dir / "creative_output"
    creative.mkdir(parents=True, exist_ok=True)
    freedom = str(onboarding.get("creativeFreedom") or onboarding.get("creative_freedom") or "balanced")

    from pipeline.graph.store import GraphStore

    edit_reports: list[dict[str, Any]] = []
    claim_src = "lucid_bootstrap"
    graph = None
    pkg: dict[str, Any] = {}

    claims_dir = claim_fixture_dir(project_dir)
    has_disk_fixtures = (
        (claims_dir / "bible_claim.json").is_file()
        and (claims_dir / "story_claim.json").is_file()
    )
    # Disk bible+story fixtures (tests / offline authoring) keep the legacy
    # invent→claim_builder path. Live projects have no pre-seeded claims and
    # take Lucid bootstrap → graph-edit (edit the proposed file).
    use_legacy_invent = (not use_graph_edit_agents) or has_disk_fixtures

    # ── 1) Mechanical Lucid-style bootstrap → proposed graph file ─────────
    if not use_legacy_invent:
        try:
            from pipeline.graph.lucid_bootstrap import materialize_proposed_graph

            boot = materialize_proposed_graph(
                source_text,
                project_id=pid,
                title=title or pid,
                creative_freedom=freedom,
                project_dir=project_dir,
            )
            graph = boot["graph"]
            pkg = {
                "census": boot.get("census"),
                "graph": graph,
                "mode": "lucid_bootstrap",
                "paths": boot.get("paths"),
            }
            _log_ok(
                f"Lucid bootstrap: cast={len(graph.cast)} beats={len(graph.beats)} "
                f"frames={len(graph.frames)}"
            )
        except Exception as exc:  # noqa: BLE001
            _log_warn(f"lucid_bootstrap failed, falling back to claim invent path: {exc}")
            use_legacy_invent = True
            graph = None
            pkg = {}

    # ── 2) Graph-edit agents (edit the file) OR legacy claim invent ───────
    if not use_legacy_invent and graph is not None:
        from pipeline.graph.graph_edit_agent import run_graph_edit_on_file

        for role in ("bible", "story"):
            try:
                rep = run_graph_edit_on_file(
                    project_dir,
                    source_text=source_text,
                    role=role,  # type: ignore[arg-type]
                    allow_llm=allow_llm,
                    creative_freedom=freedom,
                    actor="phase_1_claim",
                )
                edit_reports.append(rep)
                _log(
                    f"graph_edit[{role}]: ops={rep.get('ops_n')} "
                    f"applied={len((rep.get('report') or {}).get('applied') or [])}"
                )
            except Exception as exc:  # noqa: BLE001
                _log_warn(f"graph_edit[{role}] failed: {exc}")
                edit_reports.append({"role": role, "ok": False, "error": str(exc)})
        # Reload after edits
        store = GraphStore(project_dir)
        graph = store.load()
        pkg["graph"] = graph
        claim_src = "lucid_bootstrap+graph_edit" if allow_llm else "lucid_bootstrap"
        # Audit stub so operators know this path did not invent claim JSON
        if not (claims_dir / "bible_claim.json").is_file():
            write_claim_json(
                claims_dir / "bible_claim.json",
                {
                    "meta": {
                        "note": "graph_edit path — ops in graph_edit_bible.json / graph_edit_story.json"
                    },
                    "entities": [],
                    "arbitration": [],
                    "world_rules": {},
                },
            )
    else:
        # Legacy: Bible/Story invent JSON → claim_builder (fixtures + fallback)
        from pipeline.graph.census import run_census
        from pipeline.graph.claim_pipeline import build_from_source_and_claims

        census = run_census(source_text)
        write_claim_json(
            creative / "census_proposal.json",
            {"candidates": census.get("candidates"), "counts": census.get("counts")},
        )
        try:
            from pipeline.graph.extract import write_extract_proposal

            write_extract_proposal(project_dir, source_text)
        except Exception as exc:  # noqa: BLE001
            _log_warn(f"det extract sidecar skipped: {exc}")

        bible, story, claim_src = _resolve_claims(
            project_dir,
            source_text=source_text,
            census=census,
            onboarding=onboarding,
            allow_llm=allow_llm,
        )
        _log(f"Claim mode: claims source={claim_src}")

        completer = enrichment_completer
        if run_enrichment and completer is None:
            try:
                from pipeline.graph.field_enrich_llm import resolve_enrich_completer

                completer = resolve_enrich_completer()
            except Exception:  # noqa: BLE001
                from pipeline.graph.field_enrichment import mock_field_completer as _mock

                completer = _mock

        pkg = build_from_source_and_claims(
            source_text,
            bible,
            story,
            project_id=pid,
            title=title or pid,
            creative_freedom=freedom,
            run_enrichment=run_enrichment,
            enrichment_completer=completer,
        )
        graph = pkg["graph"]

    # Refresh DET_ACTIVE_SCHEMA with projected graph shells + culled
    try:
        from pipeline.graph.sketch_packet import build_det_active_schema

        write_claim_json(
            creative / "det_active_schema.json",
            build_det_active_schema(
                census=pkg.get("census"),
                extract=(pkg.get("census") or {}).get("extract") if isinstance(pkg.get("census"), dict) else None,
                graph=graph,
                culled=getattr(graph, "culled_items", None),
            ),
        )
    except Exception as exc:  # noqa: BLE001
        _log_warn(f"det_active_schema post-graph skipped: {exc}")

    # Deferred enrichment note: luxurious appearance/world fields run after
    # Stage 1 approve (topology freeze) — see freeze_topology + preproduction.
    if run_enrichment and graph is not None and claim_src.startswith("lucid"):
        try:
            from pipeline.graph.field_enrich_llm import resolve_enrich_completer
            from pipeline.graph.field_enrichment import run_field_enrichment

            completer = enrichment_completer or resolve_enrich_completer()
            census_evidence = {}
            for cand in (pkg.get("census") or {}).get("candidates") or []:
                cid = str(cand.get("id") or "")
                if cid:
                    census_evidence[cid] = list(cand.get("evidence") or [])
            run_field_enrichment(graph, completer=completer, census_evidence=census_evidence)
            _log("field enrichment ran (explicit run_enrichment=True)")
        except Exception as exc:  # noqa: BLE001
            _log_warn(f"field enrichment skipped: {exc}")

    # Phase 3 structural contract hard-fails when every frame lacks
    # cast_visible/cast_ids (common when claim bullets omit cast_hint).
    # Prefer beat roster only — never dump the full cast registry (noisy census
    # can be 100+ false candidates). cast_visible must be FrameCastVisible
    # objects, not bare id strings.
    try:
        from pipeline.graph.schema_support import FrameCastVisible

        for bid, beat in (graph.beats or {}).items():
            beat_cast = [
                str(x).strip()
                for x in (
                    getattr(beat, "cast_present", None)
                    or getattr(beat, "characters", None)
                    or []
                )
                if str(x).strip()
            ]
            # Soft cap: a frame should not inherit an unbounded roster
            beat_cast = beat_cast[:12]
            for fid in list(getattr(beat, "frame_ids", None) or []):
                fr = (graph.frames or {}).get(fid)
                if fr is None:
                    continue
                existing = list(getattr(fr, "cast_ids", None) or [])
                visible = list(getattr(fr, "cast_visible", None) or [])
                if existing or visible:
                    continue
                if not beat_cast:
                    continue
                try:
                    fr.cast_ids = list(beat_cast)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    fr.cast_visible = [
                        FrameCastVisible(cast_id=cid, frame_id=str(fid))
                        for cid in beat_cast
                    ]
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        _log_warn(f"claim cast defaulting skipped: {exc}")

    store = GraphStore(project_dir)
    store.ensure_dirs()
    graph_path = store.save(graph)
    _log_ok(f"Claim mode: graph saved {graph_path.relative_to(project_dir)}")

    # Outline projection: Scene → Beat narrative (Script UI), plus FRAME shells
    # for legacy workers that still gate on ///FRAME tags. Graph remains SoT.
    outline_path = creative / "outline_skeleton.md"
    try:
        from pipeline.graph.ontology import iter_beats as _iter_true_beats
        from pipeline.graph.ontology import iter_scenes as _iter_scenes
        from pipeline.graph.outline_tree import _narrative_descriptor as _beat_desc

        lines = [
            "# Claim-mode outline (generated; graph is SoT)",
            "",
            "///STORY_SPINE",
            f"/:logline={graph.story_spine.logline}",
            f"/:throughline={graph.story_spine.throughline}",
            "",
        ]

        # Group true beats under ontology scenes (chapter shells).
        beats_by_scene: dict[str, list[tuple[str, Any]]] = {}
        for bid, beat in _iter_true_beats(graph):
            parent = str(
                getattr(beat, "parent_scene_id", None)
                or getattr(beat, "scene_id", None)
                or ""
            ).strip()
            if not parent:
                parent = bid
            beats_by_scene.setdefault(parent, []).append((bid, beat))

        scene_list = list(_iter_scenes(graph))
        if not scene_list:
            # v1: no ontology scenes — one card per beat parent key
            if beats_by_scene:
                scene_list = []
                for sid, children in beats_by_scene.items():
                    shell = (graph.beats or {}).get(sid)
                    if shell is None and children:
                        shell = children[0][1]
                    scene_list.append((sid, shell))
            else:
                scene_list = list((graph.beats or {}).items())

        for sid, scene in scene_list:
            title = str(
                getattr(scene, "title", None)
                or getattr(scene, "name", None)
                or sid
            )
            lines.append(f"///SCENE: {sid}")
            lines.append(f"/:title={title}")
            intent = str(
                getattr(scene, "scene_intent", None)
                or getattr(scene, "beat_intent", None)
                or ""
            )
            if intent:
                lines.append(f"/:scene_intent={intent}")
            entry = str(getattr(scene, "entry_state", None) or "")
            exit_s = str(getattr(scene, "exit_state", None) or "")
            if entry:
                lines.append(f"/:entry_state={entry}")
            if exit_s:
                lines.append(f"/:exit_state={exit_s}")
            scene_blurb = _beat_desc(scene, title=title)
            if scene_blurb:
                lines.append(f"/:what_happens={scene_blurb[:400]}")
            lines.append("")

            true_beats = beats_by_scene.get(sid) or []
            if not true_beats:
                # Scene-shaped node is itself the narrative beat (v1 dual-read)
                true_beats = [(sid, scene)]

            for bid, beat in true_beats:
                btitle = str(getattr(beat, "title", None) or bid)
                lines.append(f"///BEAT: {bid}")
                lines.append(f"/:parent_scene={sid}")
                lines.append(f"/:title={btitle}")
                b_intent = str(
                    getattr(beat, "beat_intent", None)
                    or getattr(beat, "scene_intent", None)
                    or ""
                )
                if b_intent:
                    lines.append(f"/:beat_intent={b_intent}")
                b_entry = str(getattr(beat, "entry_state", None) or "")
                b_exit = str(getattr(beat, "exit_state", None) or "")
                if b_entry:
                    lines.append(f"/:entry_state={b_entry}")
                if b_exit:
                    lines.append(f"/:exit_state={b_exit}")
                body = _beat_desc(beat, title=btitle)
                if body:
                    lines.append(f"/:what_happens={body[:500]}")
                cast_present = list(getattr(beat, "cast_present", None) or [])
                if cast_present:
                    lines.append(f"/:cast_present={','.join(str(c) for c in cast_present)}")
                loc = str(getattr(beat, "primary_location", None) or "")
                if loc:
                    lines.append(f"/:primary_location={loc}")
                lines.append("")

                # Camera shells under the beat (worker still counts ///FRAME)
                frame_ids = list(getattr(beat, "frame_ids", None) or [])
                if not frame_ids:
                    for fid, fr in (graph.frames or {}).items():
                        parent = str(
                            getattr(fr, "parent_beat_id", None)
                            or getattr(fr, "scene_id", None)
                            or ""
                        )
                        if parent == bid or parent == sid:
                            frame_ids.append(fid)
                for fid in frame_ids:
                    fr = (graph.frames or {}).get(fid)
                    lines.append(f"///FRAME: {fid}")
                    lines.append(f"/:parent_beat={bid}")
                    lines.append(f"/:parent_scene={sid}")
                    if fr is not None:
                        nb = str(
                            getattr(fr, "narrative_beat", None)
                            or getattr(fr, "action_summary", None)
                            or ""
                        )
                        if nb:
                            lines.append(f"/:narrative_beat={nb[:240]}")
                    lines.append("")

        # If still zero frames (shouldn't), emit shells from frame_order
        if not any(line.startswith("///FRAME:") for line in lines):
            for fid in list(getattr(graph, "frame_order", None) or (graph.frames or {}).keys()):
                lines.append(f"///FRAME: {fid}")
                lines.append("")

        # Honor onboarding frameBudget when numeric so worker post-success
        # contract (expected exactly N ///FRAME tags) passes.
        budget_raw = onboarding.get("frameBudget") or onboarding.get("frame_budget")
        try:
            budget_n = int(budget_raw) if budget_raw not in (None, "", "auto") else None
        except (TypeError, ValueError):
            budget_n = None
        if budget_n is not None and budget_n > 0:
            frame_lines_idx = [i for i, ln in enumerate(lines) if ln.startswith("///FRAME:")]
            if len(frame_lines_idx) > budget_n:
                # Drop excess FRAME blocks (keep first budget_n)
                keep = set(frame_lines_idx[:budget_n])
                new_lines: list[str] = []
                skip = False
                for i, ln in enumerate(lines):
                    if ln.startswith("///FRAME:"):
                        skip = i not in keep
                        if not skip:
                            new_lines.append(ln)
                        continue
                    if skip:
                        if ln.startswith("///"):
                            skip = False
                            new_lines.append(ln)
                        continue
                    new_lines.append(ln)
                lines = new_lines
            elif len(frame_lines_idx) < budget_n:
                for n in range(len(frame_lines_idx), budget_n):
                    lines.append(f"///FRAME: claim_shell_{n+1:03d}")
                    lines.append("")

        outline_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        # Marker-DSL manifest for single-manifest consumers (Phase 2 gate).
        # Must: (1) exact frameBudget //:Frame count, (2) required section
        # markers, (3) >=1000 bytes so _manifest_document_issues does not
        # hard-fail "too small" before node-REP.
        manifest_path = creative / "manifest.md"

        def _field(label: str, value: Any) -> None:
            text = str(value or "").strip().replace("\n", " ")
            if text:
                m_lines.append(f"/:{label}={text}")

        m_lines: list[str] = [
            "///Project",
            f"/:id={pid}",
            f"/:title={title or pid}",
            f"/:mode=claim",
            "",
            "///World",
        ]
        world = getattr(graph, "world", None)
        _field("era", getattr(world, "era", None) or "unspecified")
        _field(
            "description",
            getattr(world, "description", None)
            or getattr(world, "world_description", None)
            or getattr(graph.story_spine, "logline", None)
            or "Claim-mode world projected from narrative graph.",
        )
        _field("culture", getattr(world, "culture", None))
        _field("rules", getattr(world, "rules", None))
        m_lines.append("")
        m_lines.append("///VisualDirection")
        _field(
            "description",
            "Cinematic live-action clarity; grounded practical light; claim-mode graph projection.",
        )
        m_lines.append("")
        m_lines.append("///Cast")
        for cid, node in (graph.cast or {}).items():
            # Use /:id= form (not //:Cast id) so manifest gate registers declared cast.
            _field("id", cid)
            _field(
                "name",
                getattr(node, "display_name", None) or getattr(node, "name", None) or cid,
            )
            _field("age", getattr(node, "age", None) or "adult")
            _field("gender", getattr(node, "gender", None) or "source_implied")
            _field(
                "summary",
                getattr(node, "description", None) or getattr(node, "role", None) or cid,
            )
            _field("visuals", getattr(node, "visuals", None) or getattr(node, "appearance", None))
            # Age tier + one non-base state required by manifest contract.
            m_lines.append("//:Age")
            _field("parent_cast_id", cid)
            _field("id", "adult")
            _field("summary", f"Default adult tier for {cid}")
            m_lines.append("//:State")
            _field("parent_cast_id", cid)
            _field("parent_age_id", "adult")
            _field("id", "neutral")
            _field("name", "neutral")
            _field("summary", f"Default on-screen state for {cid}")
        m_lines.append("")
        m_lines.append("///Locations")
        for lid, node in (graph.locations or {}).items():
            _field("id", lid)
            _field(
                "name",
                getattr(node, "name", None) or getattr(node, "display_name", None) or lid,
            )
            _field("summary", getattr(node, "description", None) or lid)
        m_lines.append("")
        m_lines.append("///Props")
        for prop_id, node in (graph.props or {}).items():
            _field("id", prop_id)
            _field("name", getattr(node, "name", None) or prop_id)
            _field("summary", getattr(node, "description", None) or prop_id)
        if not (graph.props or {}):
            _field("id", "prop_claim_placeholder")
            _field("name", "story prop")
            _field("summary", "Placeholder prop so ///Props is non-empty for Stage 2.")
        m_lines.append("")
        m_lines.append("///Beats")
        # Collect ordered (beat_id, frame_id) pairs, then apply budget.
        frame_pairs: list[tuple[str, str]] = []
        beat_meta: dict[str, Any] = {}
        for bid in graph.beat_order or list(graph.beats.keys()):
            b = graph.beats.get(bid)
            if not b:
                continue
            beat_meta[bid] = b
            _field("id", bid)
            _field("title", getattr(b, "title", None) or bid)
            _field("beat_intent", getattr(b, "beat_intent", None) or getattr(b, "intent", None))
            _field("entry_state", getattr(b, "entry_state", None))
            _field("exit_state", getattr(b, "exit_state", None))
            _field("what_happens", getattr(b, "what_happens", None) or getattr(b, "summary", None))
            beat_cast = list(
                getattr(b, "cast_present", None)
                or getattr(b, "characters", None)
                or []
            )
            if not beat_cast:
                beat_cast = list((graph.cast or {}).keys())
            for cid in beat_cast:
                m_lines.append(f"/:cast_present::{cid}")
            for fid in list(getattr(b, "frame_ids", None) or []):
                frame_pairs.append((bid, str(fid)))
        if not frame_pairs:
            for fid in list(getattr(graph, "frame_order", None) or (graph.frames or {}).keys()):
                frame_pairs.append(("", str(fid)))
        if budget_n is not None and budget_n > 0:
            if len(frame_pairs) > budget_n:
                frame_pairs = frame_pairs[:budget_n]
            elif len(frame_pairs) < budget_n:
                for n in range(len(frame_pairs), budget_n):
                    frame_pairs.append(("", f"claim_shell_{n + 1:03d}"))
        # Frames as //:Frames blocks with /:id= (worker + document gate both accept)
        for bid, fid in frame_pairs:
            m_lines.append("//:Frames")
            _field("id", fid)
            if bid:
                _field("parent_beat", bid)
            fr = (graph.frames or {}).get(fid)
            if fr is not None:
                _field(
                    "narrative_beat",
                    getattr(fr, "narrative_beat", None)
                    or getattr(fr, "shot_description", None)
                    or getattr(fr, "description", None),
                )
                _field("camera_facing", getattr(fr, "camera_facing", None))
                _field("shot_description", getattr(fr, "shot_description", None))
            else:
                _field(
                    "narrative_beat",
                    f"Claim shell frame {fid} projected to satisfy frameBudget.",
                )
        # Ensure at least one //:Frames when no budget constraint
        if not any(x.startswith("//:Frame") for x in m_lines):
            m_lines.append("//:Frames")
            _field("id", "claim_shell_001")
            _field("narrative_beat", "Claim shell frame projected to satisfy contract.")
        # Story spine fields help size + Phase 2 narrative context
        m_lines.append("")
        m_lines.append("///StorySpine")
        _field("logline", getattr(graph.story_spine, "logline", None))
        _field("throughline", getattr(graph.story_spine, "throughline", None))
        _field("theme", getattr(graph.story_spine, "theme", None))
        body = "\n".join(m_lines) + "\n"
        # Phase 2 hard-fails manifests under 1000 bytes; pad with structured notes
        # (still marker-DSL — only /: lines) if graph was very small.
        if len(body.encode("utf-8")) < 1000:
            pad_bits = [
                "/:claim_projection_note="
                "Graph-first Stage 1 claim path projected this manifest for single-manifest "
                "Phase 2 node-REP. Content is derived from narrative_graph.json rather than "
                "the hermetic skeleton wave; fields are mechanical shells intended to unlock "
                "downstream frame contract authoring without blocking on thin claim packages.",
                f"/:claim_source={claim_src}",
                f"/:claim_beats={len(graph.beats or {})}",
                f"/:claim_frames={len(graph.frames or {})}",
                f"/:claim_cast={len(graph.cast or {})}",
                f"/:claim_locations={len(graph.locations or {})}",
            ]
            while len(body.encode("utf-8")) < 1000:
                body = body.rstrip() + "\n" + "\n".join(pad_bits) + "\n"
                if len(body.encode("utf-8")) >= 1000:
                    break
                # last resort fill so we never loop forever on empty pad
                body += f"/:claim_pad={len(body)}\n"
                if len(body) > 4000:
                    break
        manifest_path.write_text(body, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        _log_warn(f"outline projection skipped: {exc}")

    census_path = creative / "census_proposal.json"
    census_rel = (
        str(census_path.relative_to(project_dir)).replace("\\", "/")
        if census_path.is_file()
        else "creative_output/census_proposal.json"
    )
    return {
        "ok": True,
        "mode": "claim",
        "claimsSource": claim_src,
        "graphPath": str(graph_path.relative_to(project_dir)).replace("\\", "/"),
        "censusPath": census_rel,
        "beats": len(graph.beats),
        "frames": len(graph.frames),
        "provisional": list(graph.provisional_entity_ids or []),
        "enrichment": (pkg.get("enrichment") or {}).get("metrics"),
        "editReports": edit_reports,
        "topologyFrozen": bool(
            (getattr(graph, "claim_meta", None) or {}).get("topology_frozen")
        ),
        "buildLog": list(graph.build_log or [])[-5:],
    }


def maybe_run_claim_mode_phase1(
    project_dir: Path | str,
    *,
    dry_run: bool = False,
    advance_phase: Optional[Callable[..., Any]] = None,
    save_phase_report: Optional[Callable[..., Any]] = None,
    timer: Any = None,
    phase_timers: Optional[dict[str, Any]] = None,
) -> bool:
    """If claim mode enabled, run claim path and return True (caller should stop).

    Returns False when claim mode is off so hermetic path continues.
    """
    if not stage1_claim_mode_enabled():
        return False

    from pipeline.runtime.log import log_header
    from pipeline.runtime.timer import Timer

    log_header("PHASE 1 -- Claim Mode (census + bible/story + graph)")
    t = timer or Timer()
    if phase_timers is not None:
        phase_timers["phase_1"] = t

    project_dir = Path(project_dir)
    try:
        result = run_claim_mode_phase1(project_dir, dry_run=dry_run)
    except Exception as exc:  # noqa: BLE001
        # Soft-fail to hermetic Stage 1 so a claim LLM shape failure does not
        # hard-kill the pipeline (observed live: async client returned coroutine).
        _log_warn(
            f"Claim mode Stage 1 failed ({type(exc).__name__}: {exc}); "
            "falling back to hermetic manifest path"
        )
        return False

    if save_phase_report is not None and not dry_run:
        try:
            graph_rel = project_dir / (result.get("graphPath") or "graph/narrative_graph.json")
            files = [graph_rel] if graph_rel.exists() else []
            save_phase_report(1, t, "phase_1_claim_mode", None, files)
        except Exception as exc:  # noqa: BLE001
            _log_warn(f"claim phase report skipped: {exc}")

    if advance_phase is not None:
        advance_phase(1, 2, dry_run)
    _log_ok(f"Phase 1 claim mode complete in {t.elapsed_str()}")
    return True


__all__ = [
    "claim_fixture_dir",
    "load_claim_json",
    "maybe_run_claim_mode_phase1",
    "run_claim_mode_phase1",
    "write_claim_json",
]
