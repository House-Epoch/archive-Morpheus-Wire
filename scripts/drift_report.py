"""Stage-0 drift report (docs/rep_migration_workflow.md 0.2).

Measures Stage-2 authoring drift on any project directory, deterministically
and offline: shot-repetition signatures, axis flips, frame_state continuity
breaks, setup/payoff drop-off, and per-frame cost/wall-time. Emits a JSON
artifact plus a readable summary so baseline (all-Grok) and hybrid runs can
be diffed at Gates 0/4/5.

Usage:
    python scripts/drift_report.py --project-dir <dir> [--label baseline_run1]
                                   [--out <dir>] [--json-only]

Reads (all optional except the frame contracts):
    creative_output/phase2_node_rep_frame_contracts.json   (primary input)
    logs/prompts.jsonl                                     (per-call trace)
    logs/pipeline/phase_N_report.json                      (phase wall time)
    project_manifest.json                                  (cost block)

Writes:
    <out>/drift_report_<label>.json
    <out>/drift_report_<label>.txt        (same text as printed summary)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# Position-coordinate jump (|dx| + |dz|, metres) tolerated between adjacent
# frames whose prior_frame_relation claims continuity.
CONTINUITY_JUMP_THRESHOLD_M = 2.5

# Relations that legitimately reset spatial/axis continuity.
RESET_RELATIONS = {"new_setup", "coverage_break", "match_cut"}

# Coarse coverage width per shot_type: cast leaving view when the shot
# narrows (or entering when it widens) is framing, not a continuity break.
SHOT_WIDTH = {
    "wide_master": 5,
    "profile_pair": 4,
    "medium_two_shot": 4,
    "over_shoulder": 3,
    "dirty_single": 3,
    "medium_single": 2,
    "close_single": 1,
    "prop_insert": 0,
}

OPPOSITE_SIDES = {
    "north": "south", "south": "north",
    "east": "west", "west": "east",
    "left": "right", "right": "left",
    "front": "behind", "behind": "front",
}

# frame_state must be a held pose ("the shot opens motionless"); these verbs
# indicate motion leaked into it.
MOTION_VERB_RE = re.compile(
    r"\b("
    r"walk(?:s|ing)?|run(?:s|ning)?|turn(?:s|ing)|mov(?:es|ing)|"
    r"step(?:s|ping)?|reach(?:es|ing)|ris(?:es|ing)|approach(?:es|ing)|"
    r"cross(?:es|ing)|enter(?:s|ing)?|exit(?:s|ing)?|lift(?:s|ing)|"
    r"throw(?:s|ing)|spin(?:s|ning)|strid(?:es|ing)|lung(?:es|ing)|"
    r"sweep(?:s|ing)|dash(?:es|ing)|leap(?:s|ing)|climb(?:s|ing)|"
    r"stumbl(?:es|ing)|rush(?:es|ing)"
    r")\b",
    re.IGNORECASE,
)


def load_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"warning: could not read {path}: {exc}", file=sys.stderr)
        return None


def camera_side(contract: dict) -> tuple[str | None, str | None]:
    """(anchor_target, side) from camera_intent.position 'target:side:dist'."""
    position = (contract.get("camera_intent") or {}).get("position") or ""
    parts = position.split(":")
    if len(parts) >= 2:
        return parts[0] or None, parts[1].lower() or None
    return None, None


def shot_signature(contract: dict) -> str:
    sv = contract.get("shot_variation") or {}
    ci = contract.get("camera_intent") or {}
    targets = ",".join(sorted(ci.get("targets") or []))
    anchor, side = camera_side(contract)
    return f"{sv.get('shot_type')}|{targets}|{anchor}:{side}"


def scene_ordered(contracts: list[dict]) -> dict[str, list[dict]]:
    scenes: dict[str, list[dict]] = defaultdict(list)
    for c in contracts:
        scenes[c.get("scene_id") or "?"].append(c)
    for frames in scenes.values():
        frames.sort(key=lambda c: c.get("local_frame") or 0)
    return dict(scenes)


# ---------------------------------------------------------------- metrics


def shot_repetition(scenes: dict[str, list[dict]]) -> dict:
    per_scene = {}
    total_pairs = total_type_repeats = total_sig_repeats = 0
    runs = []
    for scene_id, frames in scenes.items():
        types = [(c.get("shot_variation") or {}).get("shot_type") for c in frames]
        sigs = [shot_signature(c) for c in frames]
        pairs = max(len(frames) - 1, 0)
        type_repeats = sum(1 for a, b in zip(types, types[1:]) if a and a == b)
        sig_repeats = sum(1 for a, b in zip(sigs, sigs[1:]) if a == b)
        # runs of >=3 identical adjacent shot_types
        i = 0
        while i < len(types):
            j = i
            while j + 1 < len(types) and types[j + 1] == types[i] and types[i]:
                j += 1
            if j - i + 1 >= 3:
                runs.append({
                    "scene_id": scene_id,
                    "shot_type": types[i],
                    "frames": [f.get("frame_id") for f in frames[i:j + 1]],
                })
            i = j + 1
        per_scene[scene_id] = {
            "shot_type_sequence": types,
            "adjacent_same_shot_type": type_repeats,
            "adjacent_same_signature": sig_repeats,
        }
        total_pairs += pairs
        total_type_repeats += type_repeats
        total_sig_repeats += sig_repeats
    return {
        "adjacent_pairs": total_pairs,
        "same_shot_type_pairs": total_type_repeats,
        "same_signature_pairs": total_sig_repeats,
        "same_shot_type_rate": round(total_type_repeats / total_pairs, 4) if total_pairs else 0.0,
        "runs_len3_plus": runs,
        "per_scene": per_scene,
    }


def axis_flips(scenes: dict[str, list[dict]]) -> dict:
    flips = []
    for scene_id, frames in scenes.items():
        for prev, cur in zip(frames, frames[1:]):
            relation = (cur.get("shot_variation") or {}).get("prior_frame_relation")
            if relation in RESET_RELATIONS:
                continue
            p_anchor, p_side = camera_side(prev)
            c_anchor, c_side = camera_side(cur)
            if not (p_anchor and c_anchor and p_side and c_side):
                continue
            if p_anchor == c_anchor and OPPOSITE_SIDES.get(p_side) == c_side:
                flips.append({
                    "scene_id": scene_id,
                    "from_frame": prev.get("frame_id"),
                    "to_frame": cur.get("frame_id"),
                    "anchor": c_anchor,
                    "sides": f"{p_side}->{c_side}",
                    "claimed_relation": relation,
                })
    return {"count": len(flips), "flips": flips}


def continuity_breaks(scenes: dict[str, list[dict]]) -> dict:
    """frame_state -> frame_state violations, checked deterministically."""
    cast_set_breaks, position_jumps, motion_leaks = [], [], []
    for scene_id, frames in scenes.items():
        for c in frames:
            state = c.get("frame_state") or ""
            hits = sorted({m.group(0).lower() for m in MOTION_VERB_RE.finditer(state)})
            if hits:
                motion_leaks.append({
                    "frame_id": c.get("frame_id"),
                    "verbs": hits,
                })
        for prev, cur in zip(frames, frames[1:]):
            relation = (cur.get("shot_variation") or {}).get("prior_frame_relation")
            if relation in RESET_RELATIONS:
                continue
            prev_cast = {b.get("cast_id"): b.get("fields") or {} for b in prev.get("cast_bundles") or []}
            cur_cast = {b.get("cast_id"): b.get("fields") or {} for b in cur.get("cast_bundles") or []}
            prev_targets = set((prev.get("camera_intent") or {}).get("targets") or [])
            cur_targets = set((cur.get("camera_intent") or {}).get("targets") or [])
            prev_width = SHOT_WIDTH.get((prev.get("shot_variation") or {}).get("shot_type"))
            cur_width = SHOT_WIDTH.get((cur.get("shot_variation") or {}).get("shot_type"))
            narrowed = prev_width is not None and cur_width is not None and cur_width < prev_width
            widened = prev_width is not None and cur_width is not None and cur_width > prev_width
            transition = (prev.get("transition_action") or "").lower()
            # cast_bundles = cast visible in frame; only flag visibility
            # changes the framing itself does not justify.
            vanished = sorted(
                c_id for c_id in set(prev_cast) - set(cur_cast)
                if c_id in cur_targets  # still a subject yet not in frame
                or (not narrowed and cur_targets == prev_targets)  # same framing, person gone
            )
            appeared = sorted(
                c_id for c_id in set(cur_cast) - set(prev_cast)
                if c_id not in cur_targets and not widened
                and c_id.replace("cast_", "") not in transition
            )
            if appeared or vanished:
                cast_set_breaks.append({
                    "scene_id": scene_id,
                    "from_frame": prev.get("frame_id"),
                    "to_frame": cur.get("frame_id"),
                    "appeared": appeared,
                    "vanished": vanished,
                    "claimed_relation": relation,
                })
            for cast_id in set(prev_cast) & set(cur_cast):
                try:
                    dx = abs(float(cur_cast[cast_id].get("x", 0)) - float(prev_cast[cast_id].get("x", 0)))
                    dz = abs(float(cur_cast[cast_id].get("z", 0)) - float(prev_cast[cast_id].get("z", 0)))
                except (TypeError, ValueError):
                    continue
                if dx + dz > CONTINUITY_JUMP_THRESHOLD_M:
                    position_jumps.append({
                        "scene_id": scene_id,
                        "from_frame": prev.get("frame_id"),
                        "to_frame": cur.get("frame_id"),
                        "cast_id": cast_id,
                        "jump_m": round(dx + dz, 2),
                        "claimed_relation": relation,
                    })
    return {
        "cast_set_breaks": {"count": len(cast_set_breaks), "items": cast_set_breaks},
        "position_jumps": {"count": len(position_jumps), "threshold_m": CONTINUITY_JUMP_THRESHOLD_M, "items": position_jumps},
        "motion_verbs_in_frame_state": {"count": len(motion_leaks), "items": motion_leaks},
    }


def relation_mismatches(scenes: dict[str, list[dict]]) -> dict:
    """prior_frame_relation accuracy vs what the signatures actually did."""
    items = []
    for scene_id, frames in scenes.items():
        for prev, cur in zip(frames, frames[1:]):
            relation = (cur.get("shot_variation") or {}).get("prior_frame_relation")
            same_sig = shot_signature(prev) == shot_signature(cur)
            if relation == "new_setup" and same_sig:
                items.append({
                    "scene_id": scene_id,
                    "frame_id": cur.get("frame_id"),
                    "claimed": relation,
                    "observed": "identical signature to prior frame",
                })
            elif relation in {"angle_change", "distance_change"} and same_sig:
                items.append({
                    "scene_id": scene_id,
                    "frame_id": cur.get("frame_id"),
                    "claimed": relation,
                    "observed": "no signature change",
                })
    return {"count": len(items), "items": items}


def payoff_dropoff(scenes: dict[str, list[dict]]) -> dict:
    """beat_1_setup sensitivities with no later beat_2_payoff in the scene.

    Textual proxy until Stage-1 beat_intent exists: pairing is positional
    (any later payoff in the same scene answers a setup), so treat the
    counts as comparative between runs, not absolute truth.
    """
    per_scene = {}
    total_setups = total_payoffs = total_orphans = 0
    for scene_id, frames in scenes.items():
        events = []  # (local_frame, role)
        for c in frames:
            for s in c.get("field_sensitivities") or []:
                role = s.get("rhythm_role")
                if role in {"beat_1_setup", "beat_2_payoff"}:
                    events.append((c.get("local_frame") or 0, role))
        setups = [f for f, r in events if r == "beat_1_setup"]
        payoff_frames = [f for f, r in events if r == "beat_2_payoff"]
        orphans = sum(1 for f in setups if not any(pf > f for pf in payoff_frames))
        per_scene[scene_id] = {
            "setups": len(setups),
            "payoffs": len(payoff_frames),
            "orphan_setups": orphans,
        }
        total_setups += len(setups)
        total_payoffs += len(payoff_frames)
        total_orphans += orphans
    return {
        "setups": total_setups,
        "payoffs": total_payoffs,
        "orphan_setups": total_orphans,
        "payoff_ratio": round(total_payoffs / total_setups, 4) if total_setups else None,
        "per_scene": per_scene,
    }


FRAME_KEY_RE = re.compile(r"^frame_contract:([^:]+)")


def cost_and_time(project_dir: Path, frame_ids: list[str]) -> dict:
    per_frame = {fid: {"llm_calls": 0, "rounds": set(), "models": set(),
                       "prompt_chars": 0, "response_chars": 0,
                       "first_ts": None, "last_ts": None}
                 for fid in frame_ids}
    scene_level_calls = 0
    other_calls = 0
    replicate_by_frame = defaultdict(int)
    trace = project_dir / "logs" / "prompts.jsonl"
    if trace.is_file():
        with trace.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind = rec.get("kind")
                if kind == "replicate.predict":
                    fid = rec.get("frame_id")
                    if fid:
                        replicate_by_frame[fid] += 1
                    continue
                if kind != "xai.chat":
                    continue
                m = FRAME_KEY_RE.match(rec.get("cache_key") or "")
                if not m or m.group(1) not in per_frame:
                    if (rec.get("cache_key") or "").split(":")[0] in {"spatial_distance", "set_designer", "prose_writer"}:
                        scene_level_calls += 1
                    else:
                        other_calls += 1
                    continue
                slot = per_frame[m.group(1)]
                slot["llm_calls"] += 1
                round_m = re.search(r":r(\d+)of(\d+)$", rec.get("cache_key") or "")
                if round_m:
                    slot["rounds"].add(int(round_m.group(1)))
                if rec.get("model"):
                    slot["models"].add(rec["model"])
                slot["prompt_chars"] += len(rec.get("system") or "") + sum(
                    len(msg.get("content") or "") for msg in rec.get("messages") or []
                )
                slot["response_chars"] += len(rec.get("response_text") or "")
                ts = rec.get("ts")
                if isinstance(ts, (int, float)):
                    slot["first_ts"] = ts if slot["first_ts"] is None else min(slot["first_ts"], ts)
                    slot["last_ts"] = ts if slot["last_ts"] is None else max(slot["last_ts"], ts)

    frames_out = {}
    for fid, slot in per_frame.items():
        frames_out[fid] = {
            "llm_calls": slot["llm_calls"],
            "rounds_seen": sorted(slot["rounds"]),
            "models": sorted(slot["models"]),
            "est_prompt_tokens": slot["prompt_chars"] // 4,
            "est_completion_tokens": slot["response_chars"] // 4,
            "trace_span_s": round(slot["last_ts"] - slot["first_ts"], 2)
            if slot["first_ts"] is not None and slot["last_ts"] is not None else None,
            "image_gen_calls": replicate_by_frame.get(fid, 0),
        }
    calls = [f["llm_calls"] for f in frames_out.values()]
    tokens = [f["est_prompt_tokens"] + f["est_completion_tokens"] for f in frames_out.values()]

    phases = {}
    pipeline_logs = project_dir / "logs" / "pipeline"
    if pipeline_logs.is_dir():
        for report_path in sorted(pipeline_logs.glob("phase_*_report.json")):
            report = load_json(report_path)
            if report:
                phases[report.get("name") or report_path.stem] = report.get("duration_seconds")

    manifest = load_json(project_dir / "project_manifest.json") or {}
    return {
        "note": "tokens estimated at chars/4 (local trace carries no usage); "
                "per-call latency unavailable locally (Supabase morpheuswire_api_call_logs is authoritative)",
        "trace_present": trace.is_file(),
        "frame_contract_llm_calls_total": sum(calls),
        "mean_llm_calls_per_frame": round(sum(calls) / len(calls), 2) if calls else 0,
        "mean_est_tokens_per_frame": int(sum(tokens) / len(tokens)) if tokens else 0,
        "scene_level_llm_calls": scene_level_calls,
        "other_llm_calls": other_calls,
        "phase_durations_s": phases,
        "manifest_cost": manifest.get("cost"),
        "per_frame": frames_out,
    }


# ---------------------------------------------------------------- report


def build_report(project_dir: Path, label: str) -> dict:
    contracts_path = project_dir / "creative_output" / "phase2_node_rep_frame_contracts.json"
    envelope = load_json(contracts_path)
    if not envelope or not envelope.get("frame_contracts"):
        raise SystemExit(f"no frame contracts at {contracts_path} — nothing to measure")
    contracts = envelope["frame_contracts"]
    scenes = scene_ordered(contracts)
    frame_ids = [c.get("frame_id") for c in contracts if c.get("frame_id")]
    return {
        "schema": "drift_report.v1",
        "label": label,
        "project_dir": str(project_dir),
        "contracts_writer": envelope.get("writer"),
        "contracts_created_at": envelope.get("created_at"),
        "frames": len(contracts),
        "scenes": len(scenes),
        "shot_repetition": shot_repetition(scenes),
        "axis_flips": axis_flips(scenes),
        "continuity": continuity_breaks(scenes),
        "prior_frame_relation_mismatches": relation_mismatches(scenes),
        "payoffs": payoff_dropoff(scenes),
        "cost": cost_and_time(project_dir, frame_ids),
    }


def summarize(r: dict) -> str:
    rep, ax, cont, rel, pay, cost = (
        r["shot_repetition"], r["axis_flips"], r["continuity"],
        r["prior_frame_relation_mismatches"], r["payoffs"], r["cost"],
    )
    lines = [
        f"DRIFT REPORT - {r['label']}",
        f"  project: {r['project_dir']}",
        f"  frames: {r['frames']} across {r['scenes']} scenes (writer: {r['contracts_writer']})",
        "",
        "  Shot repetition",
        f"    adjacent same-shot_type pairs: {rep['same_shot_type_pairs']}/{rep['adjacent_pairs']}"
        f" (rate {rep['same_shot_type_rate']})",
        f"    adjacent identical full signatures: {rep['same_signature_pairs']}",
        f"    runs of >=3 identical shot_types: {len(rep['runs_len3_plus'])}",
        "",
        f"  Axis flips (same anchor, opposite side, continuity claimed): {ax['count']}",
        "",
        "  Continuity (frame_state -> frame_state)",
        f"    cast-set breaks: {cont['cast_set_breaks']['count']}",
        f"    position jumps > {cont['position_jumps']['threshold_m']}m: {cont['position_jumps']['count']}",
        f"    motion verbs leaked into frame_state: {cont['motion_verbs_in_frame_state']['count']} frames",
        "",
        f"  prior_frame_relation mismatches: {rel['count']}",
        "",
        "  Setup/payoff (positional proxy)",
        f"    setups {pay['setups']} / payoffs {pay['payoffs']} / orphan setups {pay['orphan_setups']}"
        f" (payoff ratio {pay['payoff_ratio']})",
        "",
        "  Cost / time" + ("" if cost.get("trace_present") else "  [logs/prompts.jsonl MISSING - call counts are zero, not free]"),
        f"    frame-contract LLM calls: {cost['frame_contract_llm_calls_total']}"
        f" (mean {cost['mean_llm_calls_per_frame']}/frame)",
        f"    mean est tokens/frame: {cost['mean_est_tokens_per_frame']}",
        f"    scene-level LLM calls: {cost['scene_level_llm_calls']},"
        f" other: {cost['other_llm_calls']}",
    ]
    for phase_name, dur in (cost.get("phase_durations_s") or {}).items():
        lines.append(f"    {phase_name}: {dur}s")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--label", default=None,
                        help="report label; defaults to the project dir name")
    parser.add_argument("--out", type=Path, default=None,
                        help="output directory (default <project-dir>/reports)")
    parser.add_argument("--json-only", action="store_true",
                        help="skip the .txt summary file (still prints)")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    if not project_dir.is_dir():
        raise SystemExit(f"not a directory: {project_dir}")
    label = args.label or project_dir.name
    out_dir = (args.out or project_dir / "reports").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    report = build_report(project_dir, label)
    summary = summarize(report)

    json_path = out_dir / f"drift_report_{label}.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if not args.json_only:
        (out_dir / f"drift_report_{label}.txt").write_text(summary + "\n", encoding="utf-8")

    print(summary)
    print(f"\n  JSON: {json_path}")


if __name__ == "__main__":
    main()
