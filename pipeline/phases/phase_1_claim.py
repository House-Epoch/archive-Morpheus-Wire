"""Phase 1 claim-mode path (opt-in ``MORPHEUSWIRE_STAGE1_MODE=claim``).

Census → Bible/Story claims (LLM or on-disk fixtures) → claim_builder →
field enrichment → ``graph/narrative_graph.json``.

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
    try:
        from pipeline import manifest_language as ml

        text = ml._read_manifest_agent_source_inputs(project_dir)
        if text and str(text).strip():
            return str(text)
    except Exception:  # noqa: BLE001
        pass
    source_dir = Path(project_dir) / "source_files"
    if source_dir.is_dir():
        chunks: list[str] = []
        for path in sorted(source_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".md", ".txt", ".fountain"}:
                try:
                    chunks.append(path.read_text(encoding="utf-8", errors="replace"))
                except Exception:  # noqa: BLE001
                    continue
        if chunks:
            return "\n\n".join(chunks)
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
    candidates = census.get("candidates") or []
    census_snip = json.dumps(candidates[:40], indent=2, ensure_ascii=False)
    source_snip = (source_text or "")[:12000]
    return (
        f"ROLE: {role} claim agent. Emit strict JSON only.\n"
        f"creative_freedom: {freedom}\n"
        f"frame_budget: {budget}\n\n"
        f"CENSUS_CANDIDATES (proposal — arbitrate, do not re-mint confirmed ids):\n"
        f"{census_snip}\n\n"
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
    from pipeline.llm.xai_client import SyncXAIClient

    client = SyncXAIClient()
    result = client.generate_json(
        schema=schema,
        system_prompt=system_prompt,
        prompt=user_prompt,
        model=model,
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
    run_enrichment: bool = True,
    enrichment_completer: Any = None,
    project_id: str = "",
    title: str = "",
) -> dict[str, Any]:
    """Execute claim-mode Stage 1. Writes graph snapshot + claim artifacts.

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

    from pipeline.graph.census import run_census
    from pipeline.graph.claim_pipeline import build_from_source_and_claims
    from pipeline.graph.field_enrichment import mock_field_completer
    from pipeline.graph.store import GraphStore

    census = run_census(source_text)
    census_path = creative / "census_proposal.json"
    write_claim_json(census_path, {"candidates": census.get("candidates"), "counts": census.get("counts")})
    # Also write O2-shaped extract for inspection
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
        creative_freedom=str(onboarding.get("creativeFreedom") or "balanced"),
        run_enrichment=run_enrichment,
        enrichment_completer=completer,
    )
    graph = pkg["graph"]
    store = GraphStore(project_dir)
    store.ensure_dirs()
    graph_path = store.save(graph)
    _log_ok(f"Claim mode: graph saved {graph_path.relative_to(project_dir)}")

    # Lightweight outline projection for legacy consumers that still read skeleton
    outline_path = creative / "outline_skeleton.md"
    try:
        lines = [
            "# Claim-mode outline (generated; graph is SoT)",
            "",
            f"## Story spine",
            f"- logline: {graph.story_spine.logline}",
            f"- throughline: {graph.story_spine.throughline}",
            "",
        ]
        for bid in graph.beat_order or list(graph.beats.keys()):
            b = graph.beats.get(bid)
            if not b:
                continue
            lines.append(f"## {bid}: {b.title or bid}")
            lines.append(f"- intent: {b.beat_intent}")
            lines.append(f"- entry: {b.entry_state}")
            lines.append(f"- exit: {b.exit_state}")
            lines.append(f"- what_happens: {b.what_happens}")
            lines.append("")
        outline_path.write_text("\n".join(lines), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        _log_warn(f"outline projection skipped: {exc}")

    return {
        "ok": True,
        "mode": "claim",
        "claimsSource": claim_src,
        "graphPath": str(graph_path.relative_to(project_dir)).replace("\\", "/"),
        "censusPath": str(census_path.relative_to(project_dir)).replace("\\", "/"),
        "beats": len(graph.beats),
        "frames": len(graph.frames),
        "provisional": list(graph.provisional_entity_ids or []),
        "enrichment": (pkg.get("enrichment") or {}).get("metrics"),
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
