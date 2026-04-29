"""REP-style coordination for parallel prose workers.

The existing pipeline already runs prose workers in parallel. This module adds
the coordination layer: each round extracts a scene decision, parses sensitivity
signals, builds story-wide coordination variables, and injects neighbor context
into the next round.
"""

from __future__ import annotations

import copy
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass
class ProseDecision:
    scene_id: str
    scene_number: int
    entry_state: dict[str, str] = field(default_factory=dict)
    exit_state: dict[str, str] = field(default_factory=dict)
    dialogue_count: int = 0
    frame_count: int = 0
    props_introduced: list[str] = field(default_factory=list)
    props_resolved: list[str] = field(default_factory=list)
    plot_threads_opened: list[str] = field(default_factory=list)
    plot_threads_closed: list[str] = field(default_factory=list)
    emotional_arc_endpoint: str = ""
    draft_path: str = ""


@dataclass
class ProseSensitivity:
    scene_id: str
    scene_number: int
    entry_sensitivity: str = ""
    exit_sensitivity: str = ""
    frame_budget_sensitivity: str = ""
    dialogue_density_sensitivity: str = ""
    tone_sensitivity: str = ""
    pacing_sensitivity: str = ""
    parser_contract_sensitivity: str = ""
    enum_vocabulary_sensitivity: str = ""
    id_consistency_sensitivity: str = ""
    frame_contract_completeness_sensitivity: str = ""
    continuity_confidence: float = 0.5
    budget_confidence: float = 0.5


@dataclass
class StoryCoordinationState:
    scene_exit_states: dict[str, dict[str, str]] = field(default_factory=dict)
    scene_entry_states: dict[str, dict[str, str]] = field(default_factory=dict)
    total_frames_used: int = 0
    per_scene_frame_counts: dict[str, int] = field(default_factory=dict)
    budget_remaining: int = 0
    emotional_arc_trajectory: list[str] = field(default_factory=list)
    dialogue_density_by_scene: dict[str, int] = field(default_factory=dict)
    open_threads: list[str] = field(default_factory=list)
    resolved_threads: list[str] = field(default_factory=list)
    round_number: int = 0


WorkerRunner = Callable[[int, str, int], Any]


def _scene_id(scene_number: int) -> str:
    return f"scene_{int(scene_number):02d}"


def _parse_key_value_block(text: str, block_name: str, scene_number: int | None = None) -> dict[str, str]:
    header_pattern = rf"^///{re.escape(block_name)}:\s*(.+)$"
    lines = text.splitlines()
    capture = False
    payload: dict[str, str] = {}
    for line in lines:
        header = re.match(header_pattern, line.strip(), flags=re.IGNORECASE)
        if header:
            raw_header = header.group(1)
            if scene_number is not None:
                scene_match = re.search(r"scene_(?:number=)?0*(\d+)|scene_number=0*(\d+)", raw_header)
                if scene_match:
                    found = int(next(group for group in scene_match.groups() if group))
                    if found != int(scene_number):
                        capture = False
                        continue
            capture = True
            payload["__header__"] = raw_header.strip()
            continue
        if capture and line.strip().startswith("///"):
            break
        if not capture:
            continue
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        key, sep, value = stripped[1:].partition(":")
        if sep:
            payload[key.strip()] = value.strip()
    return payload


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def _parse_state_map(value: str) -> dict[str, str]:
    state: dict[str, str] = {}
    for item in _split_csv(value):
        key, sep, val = item.partition("=")
        if sep and key.strip():
            state[key.strip()] = val.strip()
    return state


def _parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float = 0.5) -> float:
    try:
        parsed = float(str(value).strip())
    except (TypeError, ValueError):
        parsed = default
    return max(0.0, min(1.0, parsed))


def extract_prose_decision(scene_draft_path: str | Path, scene_id: str | None = None) -> ProseDecision:
    """Extract a scene decision from a draft file.

    The parser prefers the authored ``///CONTRACT`` block and falls back to
    counting frame/dialogue tags when the block is missing or partial.
    """
    path = Path(scene_draft_path)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    number_match = re.search(r"scene_(\d+)_draft", path.name)
    scene_number = int(number_match.group(1)) if number_match else 0
    inferred_scene_id = scene_id or _scene_id(scene_number)
    contract = _parse_key_value_block(text, "CONTRACT", scene_number or None)
    header = contract.get("__header__", "")
    header_scene_id = ""
    id_match = re.search(r"scene_id=([A-Za-z0-9_-]+)", header)
    if id_match:
        header_scene_id = id_match.group(1)
    number_match = re.search(r"scene_number=0*(\d+)", header)
    if number_match:
        scene_number = int(number_match.group(1))
    if not scene_number:
        num_match = re.search(r"scene_0*(\d+)", header_scene_id or inferred_scene_id)
        scene_number = int(num_match.group(1)) if num_match else 0

    dialogue_count = _parse_int(contract.get("dialogue_count"), len(re.findall(r"^///DLG:", text, flags=re.MULTILINE)))
    frame_count = _parse_int(
        contract.get("frame_count"),
        len(
            re.findall(
                r"^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DLG:|CONTRACT:|SENSITIVITY:)",
                text,
                flags=re.MULTILINE,
            )
        ),
    )
    return ProseDecision(
        scene_id=header_scene_id or inferred_scene_id,
        scene_number=scene_number,
        entry_state=_parse_state_map(contract.get("entry_state", "")),
        exit_state=_parse_state_map(contract.get("exit_state", "")),
        dialogue_count=dialogue_count,
        frame_count=frame_count,
        props_introduced=_split_csv(contract.get("props_introduced", "")),
        props_resolved=_split_csv(contract.get("props_resolved", "")),
        plot_threads_opened=_split_csv(contract.get("plot_threads_opened", "")),
        plot_threads_closed=_split_csv(contract.get("plot_threads_closed", "")),
        emotional_arc_endpoint=str(contract.get("emotional_arc_endpoint") or "").strip(),
        draft_path=str(path),
    )


def extract_prose_sensitivity(agent_output: str, scene_id: str | None = None, scene_number: int = 0) -> ProseSensitivity:
    """Parse a prose worker ``///SENSITIVITY`` block from stdout or draft text."""
    block = _parse_key_value_block(agent_output or "", "SENSITIVITY", scene_number or None)
    header = block.get("__header__", "")
    header_scene_id = scene_id or ""
    id_match = re.search(r"scene_id=([A-Za-z0-9_-]+)", header)
    if id_match:
        header_scene_id = id_match.group(1)
    number_match = re.search(r"scene_number=0*(\d+)", header)
    if number_match:
        scene_number = int(number_match.group(1))
    if not scene_number:
        num_match = re.search(r"scene_0*(\d+)", header_scene_id)
        scene_number = int(num_match.group(1)) if num_match else 0
    return ProseSensitivity(
        scene_id=header_scene_id or _scene_id(scene_number),
        scene_number=scene_number,
        entry_sensitivity=str(block.get("entry_sensitivity") or "").strip(),
        exit_sensitivity=str(block.get("exit_sensitivity") or "").strip(),
        frame_budget_sensitivity=str(block.get("frame_budget_sensitivity") or "").strip(),
        dialogue_density_sensitivity=str(block.get("dialogue_density_sensitivity") or "").strip(),
        tone_sensitivity=str(block.get("tone_sensitivity") or "").strip(),
        pacing_sensitivity=str(block.get("pacing_sensitivity") or "").strip(),
        parser_contract_sensitivity=str(block.get("parser_contract_sensitivity") or "").strip(),
        enum_vocabulary_sensitivity=str(block.get("enum_vocabulary_sensitivity") or "").strip(),
        id_consistency_sensitivity=str(block.get("id_consistency_sensitivity") or "").strip(),
        frame_contract_completeness_sensitivity=str(
            block.get("frame_contract_completeness_sensitivity") or ""
        ).strip(),
        continuity_confidence=_parse_float(block.get("continuity_confidence"), 0.5),
        budget_confidence=_parse_float(block.get("budget_confidence"), 0.5),
    )


def build_story_coordination_state(
    decisions: dict[int, ProseDecision],
    *,
    frame_budget: int | None = None,
    round_number: int = 0,
) -> StoryCoordinationState:
    total_frames = sum(decision.frame_count for decision in decisions.values())
    open_threads: list[str] = []
    resolved_threads: list[str] = []
    for decision in decisions.values():
        open_threads.extend(decision.plot_threads_opened)
        resolved_threads.extend(decision.plot_threads_closed)
    return StoryCoordinationState(
        scene_exit_states={decision.scene_id: dict(decision.exit_state) for decision in decisions.values()},
        scene_entry_states={decision.scene_id: dict(decision.entry_state) for decision in decisions.values()},
        total_frames_used=total_frames,
        per_scene_frame_counts={decision.scene_id: decision.frame_count for decision in decisions.values()},
        budget_remaining=max(0, int(frame_budget or 0) - total_frames) if frame_budget else 0,
        emotional_arc_trajectory=[decision.emotional_arc_endpoint for _, decision in sorted(decisions.items())],
        dialogue_density_by_scene={decision.scene_id: decision.dialogue_count for decision in decisions.values()},
        open_threads=list(dict.fromkeys(open_threads)),
        resolved_threads=list(dict.fromkeys(resolved_threads)),
        round_number=round_number,
    )


def aggregate_neighbor_sensitivities(
    scene_id: str,
    story_state: StoryCoordinationState,
    neighbor_decisions: dict[str, ProseDecision | None],
    neighbor_sensitivities: dict[str, ProseSensitivity | None],
) -> dict[str, Any]:
    return {
        "scene_id": scene_id,
        "story_state": copy.deepcopy(story_state.__dict__),
        "prev_scene": _decision_payload(neighbor_decisions.get("prev")),
        "next_scene": _decision_payload(neighbor_decisions.get("next")),
        "prev_sensitivity": _sensitivity_payload(neighbor_sensitivities.get("prev")),
        "next_sensitivity": _sensitivity_payload(neighbor_sensitivities.get("next")),
    }


def _decision_payload(decision: ProseDecision | None) -> dict[str, Any] | None:
    if decision is None:
        return None
    return {
        "scene_id": decision.scene_id,
        "scene_number": decision.scene_number,
        "entry_state": decision.entry_state,
        "exit_state": decision.exit_state,
        "dialogue_count": decision.dialogue_count,
        "frame_count": decision.frame_count,
        "emotional_arc_endpoint": decision.emotional_arc_endpoint,
    }


def _sensitivity_payload(sensitivity: ProseSensitivity | None) -> dict[str, Any] | None:
    if sensitivity is None:
        return None
    return {
        "entry_sensitivity": sensitivity.entry_sensitivity,
        "exit_sensitivity": sensitivity.exit_sensitivity,
        "frame_budget_sensitivity": sensitivity.frame_budget_sensitivity,
        "dialogue_density_sensitivity": sensitivity.dialogue_density_sensitivity,
        "tone_sensitivity": sensitivity.tone_sensitivity,
        "pacing_sensitivity": sensitivity.pacing_sensitivity,
        "parser_contract_sensitivity": sensitivity.parser_contract_sensitivity,
        "enum_vocabulary_sensitivity": sensitivity.enum_vocabulary_sensitivity,
        "id_consistency_sensitivity": sensitivity.id_consistency_sensitivity,
        "frame_contract_completeness_sensitivity": sensitivity.frame_contract_completeness_sensitivity,
        "continuity_confidence": sensitivity.continuity_confidence,
        "budget_confidence": sensitivity.budget_confidence,
    }


def inject_prose_coordination_context(
    prose_prefix: str,
    story_state: StoryCoordinationState,
    prev_decision: ProseDecision | None,
    next_decision: ProseDecision | None,
    prev_sensitivity: ProseSensitivity | None,
    next_sensitivity: ProseSensitivity | None,
    round_number: int,
) -> str:
    context = aggregate_neighbor_sensitivities(
        "",
        story_state,
        {"prev": prev_decision, "next": next_decision},
        {"prev": prev_sensitivity, "next": next_sensitivity},
    )
    return (
        prose_prefix.rstrip()
        + "\n\nREP COORDINATION CONTEXT:\n"
        + f"round: {round_number}\n"
        + f"previous_scene: {context['prev_scene']}\n"
        + f"next_scene: {context['next_scene']}\n"
        + f"previous_sensitivity: {context['prev_sensitivity']}\n"
        + f"next_sensitivity: {context['next_sensitivity']}\n"
        + f"story_state: {context['story_state']}\n"
        + "REP PARSABLE OUTPUT SENSITIVITY TEMPLATE:\n"
        + "- Treat neighbor decisions as the current coordination variables.\n"
        + "- For continuity drift, edit entry_state/exit_state and the exact affected frame contract fields.\n"
        + "- For parser drift, emit canonical enum values only; never combine enum tokens.\n"
        + "- For ID drift, replace aliases with canonical cast_/prop_/loc_ IDs from the skeleton.\n"
        + "- For completeness drift, add the missing frame/cast/prop/location contract key group before changing prose.\n"
        + "Adjust only your assigned scene draft to resolve continuity, budget, tone, pacing, or parser-contract drift.\n"
    )


def compute_continuity_drift(
    prev_round_decisions: dict[int, ProseDecision],
    curr_decisions: dict[int, ProseDecision],
) -> int:
    """Count adjacent entry/exit mismatches in the current decision chain."""
    del prev_round_decisions
    drift = 0
    ordered = sorted(curr_decisions)
    for left, right in zip(ordered, ordered[1:]):
        left_exit = curr_decisions[left].exit_state
        right_entry = curr_decisions[right].entry_state
        shared_keys = set(left_exit) & set(right_entry)
        drift += sum(1 for key in shared_keys if left_exit.get(key) != right_entry.get(key))
    return drift


def _draft_path_for(skeleton_path: str | Path, scene_number: int) -> Path:
    creative_dir = Path(skeleton_path).parent
    return creative_dir / "scenes" / f"scene_{scene_number:02d}_draft.md"


def _worker_output_text(result: Any) -> str:
    chunks: list[str] = []
    for attr in ("stdout", "stderr"):
        value = getattr(result, attr, "")
        if value:
            chunks.append(str(value))
    if isinstance(result, str):
        chunks.append(result)
    return "\n".join(chunks)


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _clean_worker_output_line(line: str) -> str:
    cleaned = _ANSI_RE.sub("", line.rstrip())
    cleaned = re.sub(r"\[prose_worker_scene_\d+\]\s*", "", cleaned)
    return cleaned


def _recover_draft_from_worker_output(scene_number: int, draft_path: Path, result: Any) -> bool:
    """Persist a draft if a worker printed valid scene text instead of writing it."""
    if draft_path.exists() and draft_path.stat().st_size >= 200:
        return False
    expected_scene_id = _scene_id(scene_number)
    lines = [_clean_worker_output_line(line) for line in _worker_output_text(result).splitlines()]
    start_index: int | None = None
    for index, line in enumerate(lines):
        if line.startswith("///SCENE:") and re.search(
            rf"\bid\s*=\s*{re.escape(expected_scene_id)}\b",
            line,
            flags=re.IGNORECASE,
        ):
            start_index = index
            break
    if start_index is None:
        return False
    captured: list[str] = []
    for line in lines[start_index:]:
        if re.fullmatch(rf"Scene\s+0*{scene_number}\s+complete\.?", line.strip(), flags=re.IGNORECASE):
            break
        captured.append(line)
    text = "\n".join(captured).strip()
    if not text.startswith("///SCENE:"):
        return False
    if "///FRAME_CONTRACT:" not in text or "///CONTRACT:" not in text or "///SENSITIVITY:" not in text:
        return False
    draft_path.parent.mkdir(parents=True, exist_ok=True)
    draft_path.write_text(text + "\n", encoding="utf-8")
    logger.info("Recovered scene %02d draft from prose worker stdout", scene_number)
    return True


def _neighbor_numbers(scene_numbers: list[int], scene_number: int) -> tuple[int | None, int | None]:
    try:
        index = scene_numbers.index(scene_number)
    except ValueError:
        return None, None
    prev_num = scene_numbers[index - 1] if index > 0 else None
    next_num = scene_numbers[index + 1] if index + 1 < len(scene_numbers) else None
    return prev_num, next_num


def _changed_or_neighbor_changed(
    scene_number: int,
    prev_round: dict[int, ProseDecision],
    current: dict[int, ProseDecision],
    scene_numbers: list[int],
) -> bool:
    if scene_number not in prev_round:
        return True
    before = prev_round.get(scene_number)
    after = current.get(scene_number)
    if before is None or after is None:
        return True
    if before.entry_state != after.entry_state or before.exit_state != after.exit_state:
        return True
    prev_num, next_num = _neighbor_numbers(scene_numbers, scene_number)
    for neighbor in (prev_num, next_num):
        if neighbor is None:
            continue
        n_before = prev_round.get(neighbor)
        n_after = current.get(neighbor)
        if n_before is None or n_after is None:
            return True
        if n_before.entry_state != n_after.entry_state or n_before.exit_state != n_after.exit_state:
            return True
    return False


def rep_prose_loop(
    scene_numbers: list[int],
    skeleton_path: str | Path,
    prompt_file: str | Path,
    *,
    worker_runner: WorkerRunner | None = None,
    max_rounds: int = 2,
    max_concurrent: int = 10,
    convergence_threshold: int = 0,
    frame_budget: int | None = None,
) -> list[Any]:
    """Run REP coordination rounds for prose workers.

    ``worker_runner(scene_number, coordination_context, round_number)`` is the
    transport hook. The pipeline supplies a runner backed by ``run_agent``.
    """
    del prompt_file
    if worker_runner is None:
        raise ValueError("rep_prose_loop requires worker_runner")
    ordered_scenes = sorted(int(num) for num in scene_numbers)
    if not ordered_scenes:
        return []

    decisions: dict[int, ProseDecision] = {}
    sensitivities: dict[int, ProseSensitivity] = {}
    prev_round_decisions: dict[int, ProseDecision] = {}
    pending = list(ordered_scenes)
    final_results: dict[int, Any] = {}
    last_drift = 0
    converged = False

    for round_number in range(1, max(1, int(max_rounds)) + 1):
        story_state = build_story_coordination_state(
            decisions,
            frame_budget=frame_budget,
            round_number=round_number,
        )
        logger.info(
            "REP prose round %d/%d: writing %d scene(s)",
            round_number,
            max_rounds,
            len(pending),
        )
        round_results: dict[int, Any] = {}
        with ThreadPoolExecutor(max_workers=max(1, min(int(max_concurrent), len(pending)))) as executor:
            futures = {}
            for scene_number in pending:
                prev_num, next_num = _neighbor_numbers(ordered_scenes, scene_number)
                context = ""
                if round_number > 1:
                    context = inject_prose_coordination_context(
                        "",
                        story_state,
                        decisions.get(prev_num or -1),
                        decisions.get(next_num or -1),
                        sensitivities.get(prev_num or -1),
                        sensitivities.get(next_num or -1),
                        round_number,
                    )
                futures[executor.submit(worker_runner, scene_number, context, round_number)] = scene_number
            for future in as_completed(futures):
                scene_number = futures[future]
                result = future.result()
                round_results[scene_number] = result
                final_results[scene_number] = result

        for scene_number in pending:
            draft_path = _draft_path_for(skeleton_path, scene_number)
            _recover_draft_from_worker_output(scene_number, draft_path, round_results.get(scene_number))
            decision = extract_prose_decision(draft_path, _scene_id(scene_number))
            decisions[scene_number] = decision
            output_text = _worker_output_text(round_results.get(scene_number))
            if draft_path.exists():
                output_text += "\n" + draft_path.read_text(encoding="utf-8", errors="replace")
            sensitivities[scene_number] = extract_prose_sensitivity(
                output_text,
                scene_id=decision.scene_id,
                scene_number=scene_number,
            )

        drift = compute_continuity_drift(prev_round_decisions, decisions)
        last_drift = drift
        logger.info("REP prose round %d drift=%d", round_number, drift)
        if round_number > 1 and drift <= convergence_threshold:
            converged = True
            break
        if round_number == 1:
            pending = list(ordered_scenes)
        else:
            pending = [
                scene_number
                for scene_number in ordered_scenes
                if _changed_or_neighbor_changed(scene_number, prev_round_decisions, decisions, ordered_scenes)
            ]
        if not pending:
            converged = True
            break
        prev_round_decisions = copy.deepcopy(decisions)

    if not converged and last_drift > convergence_threshold:
        logger.warning(
            "rep_coordination_stall: prose REP exhausted max rounds with drift=%d threshold=%d",
            last_drift,
            convergence_threshold,
            extra={"event": "rep_coordination_stall", "drift": last_drift, "threshold": convergence_threshold},
        )

    return [final_results.get(scene_number) for scene_number in ordered_scenes]


__all__ = [
    "ProseDecision",
    "ProseSensitivity",
    "StoryCoordinationState",
    "aggregate_neighbor_sensitivities",
    "build_story_coordination_state",
    "compute_continuity_drift",
    "extract_prose_decision",
    "extract_prose_sensitivity",
    "inject_prose_coordination_context",
    "rep_prose_loop",
]
