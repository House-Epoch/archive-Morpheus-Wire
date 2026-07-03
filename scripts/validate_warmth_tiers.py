#!/usr/bin/env python3
"""Live end-to-end validation of per-tier creative-freedom *warmth*.

This exercises the real structured-output path the pipeline uses (grok-latest +
``response_format=json_schema`` via ``SyncXAIClient.generate_json``) at each
creative-freedom tier's auto-derived sampling temperature, then optionally
closes the loop with a real Nano Banana (Replicate ``google/nano-banana-2``)
render per tier.

It answers the question that motivated the warmth change: *does raising the
temperature for ``creative``/``unbounded`` (0.7 / 0.95) break the JSON schema or
the usability of the output?* For each tier it runs N independent generations
of the production ``MANIFEST_SKELETON_SCHEMA`` and records:

  * parse/schema validity  (did Grok return a schema-valid dict, or truncate?)
  * creativity signal       (# cast / locations / beats / props, output size)
  * latency

Requires live credentials (already present in this environment):
  * ``XAI_API_KEY`` / ``GROK_API_KEY``  — Grok text generation
  * ``REPLICATE_API_TOKEN``             — Nano Banana image render (``--images``)

Usage::

    .venv/bin/python scripts/validate_warmth_tiers.py --runs 3 --images

Nothing here is wired into CI: it makes real, paid API calls and is meant to be
run by hand when tuning the warmth gradient.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

import httpx
import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.morpheuswire_contracts import (
    CREATIVE_FREEDOM_TIERS,
    creative_freedom_contract,
    creative_freedom_temperature,
)
from pipeline.llm.xai_client import SyncXAIClient
from pipeline.manifest_language import MANIFEST_FRAME_BATCH_SCHEMA, MANIFEST_SKELETON_SCHEMA

# A deliberately spare premise. ``strict`` should stay minimal and faithful;
# ``unbounded`` has room to invent an entire world from the seed. (Egypt seed
# chosen to mirror the operator's own probe history.)
SEED_PREMISE = (
    "A lone archaeologist, Mara, lowers herself into a sealed chamber beneath "
    "the sands of Egypt and finds a single sealed sarcophagus and a warning "
    "carved above the door."
)

SKELETON_SYSTEM_PROMPT = (
    "You are the Phase 1 narrative manifest agent for Morpheus Wire. From the "
    "supplied premise and creative-freedom contract, emit a JSON manifest "
    "skeleton (project, world, visual, cast, locations, props, beats) that a "
    "downstream video pipeline will build. Populate cast, locations, props and "
    "beats with concrete, production-usable detail appropriate to the tier."
)


def build_prompt(tier: str, run_index: int) -> str:
    contract = creative_freedom_contract(tier)
    return (
        f"## Creative Freedom Tier: {tier}\n"
        f"Philosophy: {contract['philosophy']}\n"
        f"Fidelity target: {contract['fidelity']}\n"
        f"Permission: {contract['permission']}\n"
        f"Dialogue policy: {contract['dialogue_policy']}\n"
        f"Honor this tier exactly: a stricter tier stays minimal and faithful "
        f"to the premise; a freer tier should invent cast, locations, props and "
        f"beats to build out a complete world.\n\n"
        f"## Premise\n{SEED_PREMISE}\n\n"
        f"## Output\nReturn the manifest skeleton JSON only.\n"
        # Nonce keeps each run an independent sample (defeats prompt-hash reuse).
        f"(independent draft #{run_index})\n"
    )


def _count(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    return len(value) if isinstance(value, list) else 0


def _dialogue_lines(data: dict[str, Any]) -> int:
    total = 0
    for beat in data.get("beats", []) or []:
        if not isinstance(beat, dict):
            continue
        for field in ("dialogue", "dialogue_lines", "lines"):
            value = beat.get(field)
            if isinstance(value, list):
                total += len(value)
    return total


def run_probe(
    label: str, temperature: float, contract_tier: str, runs: int, max_tokens: int
) -> dict[str, Any]:
    client = SyncXAIClient()
    results: list[dict[str, Any]] = []
    ts = int(time.time())

    for i in range(runs):
        record: dict[str, Any] = {"run": i, "ok": False}
        start = time.perf_counter()
        try:
            data = client.generate_json(
                schema=MANIFEST_SKELETON_SCHEMA,
                prompt=build_prompt(contract_tier, i),
                system_prompt=SKELETON_SYSTEM_PROMPT,
                model="grok-latest",
                temperature=temperature,
                max_tokens=max_tokens,
                schema_name="manifest_skeleton",
                cache_key=f"warmth_probe:{label}:{i}:{ts}",
            )
            elapsed = time.perf_counter() - start
            if not isinstance(data, dict):
                raise TypeError(f"expected dict, got {type(data).__name__}")
            # Strict schema check — does the live output validate against the
            # exact production schema?
            schema_valid = True
            schema_error = ""
            try:
                jsonschema.validate(instance=data, schema=MANIFEST_SKELETON_SCHEMA)
            except jsonschema.ValidationError as exc:  # pragma: no cover - live
                schema_valid = False
                schema_error = str(exc.message)[:160]
            n_beats = _count(data, "beats")
            # Production acceptance bar — mirrors manifest_language, which keeps
            # a skeleton when ANY spine field is populated. It does NOT run full
            # jsonschema, so nested minItems nits do not fail a real build.
            pipeline_ok = bool(
                any(data.get(k) for k in ("cast", "locations", "world", "beats"))
            )
            record.update(
                ok=True,
                latency_s=round(elapsed, 2),
                schema_valid=schema_valid,
                schema_error=schema_error,
                pipeline_ok=pipeline_ok,
                usable=pipeline_ok,
                n_cast=_count(data, "cast"),
                n_locations=_count(data, "locations"),
                n_props=_count(data, "props"),
                n_beats=n_beats,
                n_dialogue=_dialogue_lines(data),
                output_chars=len(json.dumps(data, ensure_ascii=False)),
                _data=data,
            )
        except Exception as exc:  # noqa: BLE001 - we want to categorize every failure
            record.update(
                ok=False,
                latency_s=round(time.perf_counter() - start, 2),
                error_type=type(exc).__name__,
                error=str(exc)[:200],
                # A JSON decode error at high temp almost always means the model
                # ran long and the structured output was truncated.
                likely_truncation="json" in type(exc).__name__.lower()
                or "expecting" in str(exc).lower(),
            )
            record["_traceback"] = traceback.format_exc()[-600:]
        results.append(record)
        status = "ok" if record["ok"] else f"FAIL({record.get('error_type')})"
        print(
            f"  [{label:<11} T={temperature:<4}] run {i + 1}/{runs}: {status} "
            f"beats={record.get('n_beats', '-')} cast={record.get('n_cast', '-')} "
            f"chars={record.get('output_chars', '-')} {record.get('latency_s', '-')}s"
        )

    ok = [r for r in results if r["ok"]]
    usable = [r for r in ok if r.get("usable")]
    summary = {
        "tier": label,
        "contract_tier": contract_tier,
        "temperature": temperature,
        "runs": runs,
        "parse_ok": len(ok),
        "pipeline_ok": sum(1 for r in ok if r.get("pipeline_ok")),
        "schema_valid": sum(1 for r in ok if r.get("schema_valid")),
        "usable": len(usable),
        "failures": [
            {k: r[k] for k in ("run", "error_type", "error", "likely_truncation")}
            for r in results
            if not r["ok"]
        ],
        "avg_beats": round(mean([r["n_beats"] for r in ok]), 1) if ok else 0,
        "avg_cast": round(mean([r["n_cast"] for r in ok]), 1) if ok else 0,
        "avg_locations": round(mean([r["n_locations"] for r in ok]), 1) if ok else 0,
        "avg_props": round(mean([r["n_props"] for r in ok]), 1) if ok else 0,
        "avg_dialogue": round(mean([r["n_dialogue"] for r in ok]), 1) if ok else 0,
        "avg_chars": round(mean([r["output_chars"] for r in ok])) if ok else 0,
        "max_chars": max([r["output_chars"] for r in ok]) if ok else 0,
        "avg_latency_s": round(mean([r["latency_s"] for r in ok]), 2) if ok else 0,
        "_runs": results,
    }
    return summary


def _image_prompt(tier: str, summary: dict[str, Any]) -> str:
    """Build a Nano Banana prompt from the best Grok draft for this tier."""
    best = next(
        (r for r in summary["_runs"] if r["ok"] and r.get("_data")),
        None,
    )
    world = ""
    first_beat = ""
    if best:
        data = best["_data"]
        world_obj = data.get("world")
        if isinstance(world_obj, dict):
            world = " ".join(
                str(v) for v in world_obj.values() if isinstance(v, str)
            )[:400]
        beats = data.get("beats") or []
        if beats and isinstance(beats[0], dict):
            first_beat = str(
                beats[0].get("summary")
                or beats[0].get("description")
                or beats[0].get("title")
                or ""
            )[:300]
    base = first_beat or SEED_PREMISE
    return (
        f"Cinematic film still, {base}. {world} "
        f"Dramatic lighting, shot on film, 16:9."
    ).strip()


def render_nano_banana(prompt: str, out_path: Path) -> dict[str, Any]:
    token = os.getenv("REPLICATE_API_TOKEN")
    if not token:
        return {"ok": False, "error": "REPLICATE_API_TOKEN not set"}
    start = time.perf_counter()
    try:
        with httpx.Client(timeout=180) as client:
            resp = client.post(
                "https://api.replicate.com/v1/models/google/nano-banana-2/predictions",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Prefer": "wait",
                },
                json={"input": {"prompt": prompt, "aspect_ratio": "16:9", "output_format": "jpg"}},
            )
        if resp.status_code >= 400:
            return {"ok": False, "error": f"HTTP {resp.status_code}: {resp.text[:200]}"}
        body = resp.json()
        output = body.get("output")
        url = output[0] if isinstance(output, list) and output else output
        if not isinstance(url, str):
            return {"ok": False, "error": f"no image url; status={body.get('status')}"}
        img = httpx.get(url, timeout=120)
        out_path.write_bytes(img.content)
        return {
            "ok": True,
            "url": url,
            "path": str(out_path),
            "bytes": len(img.content),
            "latency_s": round(time.perf_counter() - start, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


# ── Frame-batch stress test ────────────────────────────────────────────────
# Larger structured output than the skeleton: a full sequence of per-frame
# contracts (MANIFEST_FRAME_BATCH_SCHEMA — the real Phase 1 frame-layer schema).
# More frames = longer JSON = the truncation failure mode warmth could trigger.

SCENE_FOR_FRAMES = (
    "Scene: Mara descends a rope into the sealed Egyptian burial chamber, sweeps "
    "her lamp across the carved walls, finds the lone sarcophagus at the center, "
    "reads the warning carved above the door, and reaches out to touch the lid."
)

FRAME_BATCH_SYSTEM_PROMPT = (
    "You are the Phase 1 frame-layer agent for Morpheus Wire. Convert the scene "
    "into a JSON frame batch conforming to the schema. Each frame is one shot in a "
    "visual sequence; populate the descriptive fields (location, cast_visible, "
    "props, background_visual_description, sfx_description, "
    "atmospheric_sound_description, shot_description, and dialogue when the tier "
    "permits) with concrete, production-usable detail appropriate to the tier."
)


def build_frame_prompt(contract_tier: str, n_frames: int, run_index: int) -> str:
    contract = creative_freedom_contract(contract_tier)
    return (
        f"## Creative Freedom Tier: {contract_tier}\n"
        f"Permission: {contract['permission']}\n"
        f"Dialogue policy: {contract['dialogue_policy']}\n\n"
        f"## Scene\n{SCENE_FOR_FRAMES}\n\n"
        f"## Task\nBreak this scene into EXACTLY {n_frames} sequential frames that "
        f"read as a continuous visual shot sequence. Emit every schema field per "
        f"frame; only include dialogue if the tier permits it.\n"
        f"Return the frame batch JSON only.\n"
        f"(independent draft #{run_index})\n"
    )


def _frame_filled(frame: Any, key: str) -> bool:
    return bool(isinstance(frame, dict) and str(frame.get(key) or "").strip())


def run_frame_batch(
    label: str,
    temperature: float,
    contract_tier: str,
    runs: int,
    max_tokens: int,
    n_frames: int,
) -> dict[str, Any]:
    client = SyncXAIClient()
    results: list[dict[str, Any]] = []
    ts = int(time.time())

    for i in range(runs):
        record: dict[str, Any] = {"run": i, "ok": False}
        start = time.perf_counter()
        try:
            data = client.generate_json(
                schema=MANIFEST_FRAME_BATCH_SCHEMA,
                prompt=build_frame_prompt(contract_tier, n_frames, i),
                system_prompt=FRAME_BATCH_SYSTEM_PROMPT,
                model="grok-latest",
                temperature=temperature,
                max_tokens=max_tokens,
                schema_name="manifest_frame_batch",
                cache_key=f"frame_batch_probe:{label}:{i}:{ts}",
            )
            elapsed = time.perf_counter() - start
            frames = data.get("frames") if isinstance(data, dict) else None
            if not isinstance(frames, list):
                raise TypeError("response missing 'frames' array")
            schema_valid = True
            schema_error = ""
            try:
                jsonschema.validate(instance=data, schema=MANIFEST_FRAME_BATCH_SCHEMA)
            except jsonschema.ValidationError as exc:  # pragma: no cover - live
                schema_valid = False
                schema_error = str(exc.message)[:160]
            n_produced = len(frames)
            # A frame is "complete" when it carries the visual spine the renderer needs.
            complete = sum(
                1 for f in frames
                if _frame_filled(f, "background_visual_description")
                and _frame_filled(f, "shot_description")
            )
            n_dialogue = sum(
                len(f.get("dialogue") or [])
                for f in frames
                if isinstance(f, dict) and isinstance(f.get("dialogue"), list)
            )
            record.update(
                ok=True,
                latency_s=round(elapsed, 2),
                schema_valid=schema_valid,
                schema_error=schema_error,
                n_frames=n_produced,
                # Exact match: a frame-budget pipeline treats over- AND
                # under-production as a miss, so don't reward overlong batches.
                target_met=n_produced == n_frames,
                frames_complete=complete,
                n_dialogue=n_dialogue,
                output_chars=len(json.dumps(data, ensure_ascii=False)),
            )
        except Exception as exc:  # noqa: BLE001
            record.update(
                ok=False,
                latency_s=round(time.perf_counter() - start, 2),
                error_type=type(exc).__name__,
                error=str(exc)[:200],
                likely_truncation="json" in type(exc).__name__.lower()
                or "expecting" in str(exc).lower(),
            )
        results.append(record)
        status = "ok" if record["ok"] else f"FAIL({record.get('error_type')})"
        print(
            f"  [{label:<11} T={temperature:<4}] run {i + 1}/{runs}: {status} "
            f"frames={record.get('n_frames', '-')}/{n_frames} "
            f"complete={record.get('frames_complete', '-')} "
            f"dlg={record.get('n_dialogue', '-')} chars={record.get('output_chars', '-')} "
            f"{record.get('latency_s', '-')}s"
        )

    ok = [r for r in results if r["ok"]]
    return {
        "tier": label,
        "contract_tier": contract_tier,
        "temperature": temperature,
        "runs": runs,
        "requested_frames": n_frames,
        "parse_ok": len(ok),
        "target_met": sum(1 for r in ok if r.get("target_met")),
        "schema_valid": sum(1 for r in ok if r.get("schema_valid")),
        "avg_frames": round(mean([r["n_frames"] for r in ok]), 1) if ok else 0,
        "avg_complete": round(mean([r["frames_complete"] for r in ok]), 1) if ok else 0,
        "avg_dialogue": round(mean([r["n_dialogue"] for r in ok]), 1) if ok else 0,
        "avg_chars": round(mean([r["output_chars"] for r in ok])) if ok else 0,
        "max_chars": max([r["output_chars"] for r in ok]) if ok else 0,
        "avg_latency_s": round(mean([r["latency_s"] for r in ok]), 2) if ok else 0,
        "failures": [
            {k: r.get(k) for k in ("run", "error_type", "error", "likely_truncation")}
            for r in results
            if not r["ok"]
        ],
        "_runs": results,
    }


def _run_frame_mode(args: argparse.Namespace, out_dir: Path, stamp: str) -> int:
    n = args.frames
    summaries: list[dict[str, Any]] = []
    if args.temps:
        print(
            f"Frame-batch stress — {n} frames, {args.runs} runs/temp, "
            f"max_tokens={args.max_tokens}, pressure={args.pressure_tier}\nTemps: {args.temps}\n"
        )
        for temp in args.temps:
            print(f"[temp {temp}] frames={n} contract={args.pressure_tier}")
            summaries.append(
                run_frame_batch(f"t{temp}", temp, args.pressure_tier, args.runs, args.max_tokens, n)
            )
            print()
    else:
        print(f"Frame-batch stress — {n} frames, {args.runs} runs/tier, max_tokens={args.max_tokens}")
        print(f"Tiers: {args.tiers}\n")
        for tier in args.tiers:
            print(f"[{tier}] frames={n} temperature={creative_freedom_temperature(tier)}")
            summaries.append(
                run_frame_batch(
                    tier, creative_freedom_temperature(tier), tier, args.runs, args.max_tokens, n
                )
            )
            print()

    print("=" * 100)
    print(
        f"{'tier':<10}{'temp':<7}{'parse':<8}{'==' + str(n):<8}{'schema*':<9}"
        f"{'frames':<8}{'complete':<10}{'dlg':<7}{'chars':<8}{'lat':<6}"
    )
    print("-" * 100)
    for s in summaries:
        print(
            f"{s['tier']:<10}{s['temperature']:<7}"
            f"{str(s['parse_ok'])+'/'+str(s['runs']):<8}"
            f"{str(s['target_met'])+'/'+str(s['runs']):<8}"
            f"{str(s['schema_valid'])+'/'+str(s['runs']):<9}"
            f"{s['avg_frames']:<8}{s['avg_complete']:<10}{s['avg_dialogue']:<7}"
            f"{s['avg_chars']:<8}{s['avg_latency_s']:<6}"
        )
    print("=" * 100)
    print(
        f"parse = valid JSON (no truncation)   =={n} = produced exactly {n} frames   "
        f"complete = frames with background+shot filled\n"
        "schema* = strict jsonschema incl. nested minItems (NOT pipeline-enforced; informational)"
    )

    for s in summaries:
        s.pop("_runs", None)
    report = {
        "generated_at": stamp,
        "mode": "frame_batch",
        "requested_frames": n,
        "runs": args.runs,
        "max_tokens": args.max_tokens,
        "model": "grok-latest",
        "schema": "manifest_frame_batch",
        "summaries": summaries,
    }
    report_path = out_dir / f"{stamp}_frames{n}_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport: {report_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=int, default=3, help="generations per tier/temperature")
    ap.add_argument("--max-tokens", type=int, default=24000, help="skeleton output ceiling")
    ap.add_argument("--images", action="store_true", help="also render 1 Nano Banana image per tier")
    ap.add_argument("--tiers", nargs="*", default=list(CREATIVE_FREEDOM_TIERS))
    ap.add_argument(
        "--temps",
        nargs="*",
        type=float,
        default=None,
        help="ceiling-finding mode: sweep these raw temperatures instead of tiers",
    )
    ap.add_argument(
        "--pressure-tier",
        default="unbounded",
        help="contract injected during a --temps sweep (max creative pressure stresses the schema hardest)",
    )
    ap.add_argument(
        "--frames",
        type=int,
        default=None,
        help="frame-batch stress test: request this many frames/run (MANIFEST_FRAME_BATCH_SCHEMA)",
    )
    ap.add_argument("--out", default="scripts/_warmth_validation")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if args.frames:
        return _run_frame_mode(args, out_dir, stamp)

    ceiling_mode = bool(args.temps)
    summaries: list[dict[str, Any]] = []
    if ceiling_mode:
        print(
            f"Ceiling sweep — {args.runs} runs/temp, max_tokens={args.max_tokens}, "
            f"pressure={args.pressure_tier}\nTemps: {args.temps}\n"
        )
        for temp in args.temps:
            print(f"[temp {temp}] contract={args.pressure_tier}")
            summaries.append(
                run_probe(f"t{temp}", temp, args.pressure_tier, args.runs, args.max_tokens)
            )
            print()
    else:
        print(f"Warmth validation — {args.runs} runs/tier, max_tokens={args.max_tokens}")
        print(f"Tiers: {args.tiers}\n")
        for tier in args.tiers:
            print(f"[{tier}] temperature={creative_freedom_temperature(tier)}")
            summaries.append(
                run_probe(tier, creative_freedom_temperature(tier), tier, args.runs, args.max_tokens)
            )
            print()

    images: dict[str, Any] = {}
    if args.images and not ceiling_mode:
        print("Rendering Nano Banana images (1 per tier)...")
        for s in summaries:
            tier = s["tier"]
            prompt = _image_prompt(tier, s)
            img_path = out_dir / f"{stamp}_{tier}.jpg"
            res = render_nano_banana(prompt, img_path)
            images[tier] = {**res, "prompt": prompt[:200]}
            status = "ok" if res.get("ok") else f"FAIL ({res.get('error')})"
            print(f"  {tier:<9}: {status}")
        print()

    # ── comparison table ───────────────────────────────────────────────────
    print("=" * 96)
    print(
        f"{'tier':<10}{'temp':<7}{'parse':<8}{'pipe-ok':<9}{'schema*':<9}"
        f"{'beats':<8}{'cast':<7}{'locs':<7}{'props':<7}{'chars':<8}{'lat':<6}"
    )
    print("-" * 96)
    for s in summaries:
        print(
            f"{s['tier']:<10}{s['temperature']:<7}"
            f"{str(s['parse_ok'])+'/'+str(s['runs']):<8}"
            f"{str(s['pipeline_ok'])+'/'+str(s['runs']):<9}"
            f"{str(s['schema_valid'])+'/'+str(s['runs']):<9}"
            f"{s['avg_beats']:<8}{s['avg_cast']:<7}{s['avg_locations']:<7}"
            f"{s['avg_props']:<7}{s['avg_chars']:<8}{s['avg_latency_s']:<6}"
        )
    print("=" * 96)
    print(
        "parse  = returned schema-valid JSON (no truncation)   "
        "pipe-ok = meets production acceptance bar\n"
        "schema* = strict jsonschema incl. nested minItems sub-arrays "
        "(NOT enforced by the pipeline; informational)"
    )

    if ceiling_mode:
        clean = [
            s for s in summaries
            if s["parse_ok"] == s["runs"] and s["pipeline_ok"] == s["runs"]
        ]
        highest_clean = max((s["temperature"] for s in clean), default=None)
        first_break = next(
            (s for s in summaries if s["parse_ok"] < s["runs"] or s["pipeline_ok"] < s["runs"]),
            None,
        )
        print()
        if highest_clean is not None:
            print(f"CEILING: highest swept temperature with 100% parse + usable = {highest_clean}")
        else:
            print("CEILING: no swept temperature held 100% parse + usable")
        if first_break is not None:
            f = first_break
            print(
                f"First degradation at T={f['temperature']}: parse "
                f"{f['parse_ok']}/{f['runs']}, usable {f['pipeline_ok']}/{f['runs']}"
            )
        else:
            print("No degradation across the swept range (schema held throughout).")

    # ── persist report (strip bulky raw data from JSON) ─────────────────────
    for s in summaries:
        for r in s["_runs"]:
            r.pop("_data", None)
            r.pop("_traceback", None)
    report = {
        "generated_at": stamp,
        "runs_per_tier": args.runs,
        "max_tokens": args.max_tokens,
        "model": "grok-latest",
        "schema": "manifest_skeleton",
        "summaries": summaries,
        "images": images,
    }
    report_path = out_dir / f"{stamp}_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
