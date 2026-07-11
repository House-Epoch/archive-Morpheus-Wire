#!/usr/bin/env python3
"""Run packaged native3d grounding and score location consistency.

Usage (from repo root)::

    set MORPHEUSWIRE_SPATIAL_BACKEND=native3d
    set MORPHEUSWIRE_NATIVE3D_REQUIRED=1
    venv\\Scripts\\python.exe scripts\\validation\\run_mapcog_grounding_rubric.py ^
      --project-dir %USERPROFILE%\\.morpheuswire-local-data\\projects\\<id> ^
      --write-grounding --score

Writes:
  {project}/spatial/rubric_report.json
  Central-Docs morpheuse-wire/logs/<stamp>_mapcog_grounding_rubric.json (if CENTRAL_DOCS_DIR set)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _frame_ids(graph) -> list[str]:
    frames = getattr(graph, "frames", None) or {}
    order = list(getattr(graph, "frame_order", None) or [])
    ids = [fid for fid in order if fid in frames]
    ids.extend(fid for fid in frames if fid not in set(ids))
    return [str(f) for f in ids]


def score_project(
    project_dir: Path,
    graph,
    grounding_summary: dict | None,
    *,
    max_frames: int | None = None,
) -> dict:
    """Automated R1–R5 rubric (0–2 each)."""
    gdir = project_dir / "frames" / "grounding"
    frames = getattr(graph, "frames", None) or {}
    frame_scores: list[dict] = []
    by_loc: dict[str, list[str]] = defaultdict(list)

    # Prefer frames that actually have grounding packs (this pass), not entire graph.
    grounded_ids: list[str] = []
    if gdir.is_dir():
        for pack in sorted(gdir.glob("*_pack.json")):
            try:
                data = json.loads(pack.read_text(encoding="utf-8"))
                fid = str(data.get("frame_id") or "").strip()
                if fid and fid in frames:
                    grounded_ids.append(fid)
            except Exception:
                continue
    if grounding_summary and isinstance(grounding_summary.get("frames"), list):
        for row in grounding_summary["frames"]:
            fid = str((row or {}).get("frame_id") or "").strip()
            if fid and fid in frames and fid not in grounded_ids:
                grounded_ids.append(fid)
    ids = grounded_ids or _frame_ids(graph)
    if max_frames is not None and max_frames > 0:
        ids = ids[: int(max_frames)]

    for fid in ids:
        frame = frames.get(fid)
        if frame is None:
            continue
        loc = str(getattr(frame, "location_id", "") or "")
        by_loc[loc].append(fid)
        safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in fid)
        cam = gdir / f"{safe}_cam.png"
        plan = gdir / f"{safe}_plan.png"
        # also accept un-sanitized names
        if not cam.is_file():
            cam = gdir / f"{fid}_cam.png"
        if not plan.is_file():
            plan = gdir / f"{fid}_plan.png"
        lead = gdir / f"{safe}_lead_instruction.txt"
        if not lead.is_file():
            lead = gdir / f"{fid}_lead_instruction.txt"
        pack_p = gdir / f"{safe}_pack.json"
        if not pack_p.is_file():
            pack_p = gdir / f"{fid}_pack.json"

        # R1 previs exists
        cam_ok = cam.is_file() and cam.stat().st_size > 2048
        plan_ok = plan.is_file() and plan.stat().st_size > 200
        if cam_ok and plan_ok:
            r1 = 2
        elif cam_ok or plan_ok:
            r1 = 1
        else:
            r1 = 0

        # R2 stamp
        r2 = 0
        act_src = ""
        try:
            from pipeline.spatial.act_frame import load_act_frame

            af = load_act_frame(
                project_dir,
                scene_id=str(getattr(frame, "scene_id", "") or ""),
                beat_id=str(getattr(frame, "parent_beat_id", "") or ""),
                frame_id=fid,
                ref=getattr(frame, "act_frame", None),
            )
            if af is not None:
                act_src = str(af.source or "")
                if act_src.startswith("native3d") or act_src in {
                    "mapcog_native", "mapcog_live", "mapcog", "place_cam"
                }:
                    r2 = 2 if str(af.camera_facing or getattr(frame, "camera_facing", "")) else 1
                elif act_src in {"fcw_shell", "mapcog_mock"}:
                    r2 = 1
        except Exception:
            pass

        # R4 landmarks / R5 lead
        lead_text = lead.read_text(encoding="utf-8") if lead.is_file() else ""
        pack = {}
        if pack_p.is_file():
            try:
                pack = json.loads(pack_p.read_text(encoding="utf-8"))
            except Exception:
                pack = {}
        landmarks = list(pack.get("landmarks") or [])
        hits = sum(1 for lm in landmarks if lm and lm.lower() in lead_text.lower())
        if hits >= 2:
            r4 = 2
        elif hits == 1 or landmarks:
            r4 = 1
        else:
            r4 = 0 if not lead_text else 1

        lead_lower = lead_text.lower()
        if (
            "camera" in lead_lower
            and "previs" in lead_lower
            and (
                "preserve this exact shot" in lead_lower
                or "keep the original camera" in lead_lower
            )
        ):
            r5 = 2
        elif "camera" in lead_text.lower():
            r5 = 1
        else:
            r5 = 0

        facing = str(getattr(frame, "camera_facing", "") or "")
        frame_scores.append({
            "frame_id": fid,
            "location_id": loc,
            "camera_facing": facing,
            "R1_previs": r1,
            "R2_stamp": r2,
            "R4_landmarks": r4,
            "R5_lead": r5,
            "act_source": act_src,
            "cam_path": str(cam) if cam.is_file() else None,
            "plan_path": str(plan) if plan.is_file() else None,
            "mean_R1_R2_R4_R5": round((r1 + r2 + r4 + r5) / 4.0, 3),
        })

    # R3 continuity by location — prefer identical env_hash from packs when present
    r3_by_loc: dict[str, int] = {}
    for loc, fids in by_loc.items():
        if not loc or len(fids) < 2:
            r3_by_loc[loc or "_none"] = 1 if loc else 0
            continue
        facings = []
        hashes: list[str] = []
        for fid in fids:
            fr = frames.get(fid)
            facings.append(str(getattr(fr, "camera_facing", "") or ""))
            safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in fid)
            pack_p = gdir / f"{safe}_pack.json"
            if not pack_p.is_file():
                pack_p = gdir / f"{fid}_pack.json"
            if pack_p.is_file():
                try:
                    ph = json.loads(pack_p.read_text(encoding="utf-8")).get("env_hash") or ""
                    if ph:
                        hashes.append(str(ph))
                except Exception:
                    pass
        unique = set(facings)
        unique_h = set(hashes)
        if hashes and len(unique_h) == 1:
            r3_by_loc[loc] = 2
        elif loc and len(unique) <= max(2, len(fids) // 2 + 1):
            r3_by_loc[loc] = 2 if not hashes else 1
        elif loc:
            r3_by_loc[loc] = 1
        else:
            r3_by_loc[loc or "_none"] = 0

    for row in frame_scores:
        row["R3_continuity"] = r3_by_loc.get(row["location_id"] or "_none", 0)
        row["mean_all_auto"] = round(
            (
                row["R1_previs"]
                + row["R2_stamp"]
                + row["R3_continuity"]
                + row["R4_landmarks"]
                + row["R5_lead"]
            )
            / 5.0,
            3,
        )

    means = {
        "R1": _mean([r["R1_previs"] for r in frame_scores]),
        "R2": _mean([r["R2_stamp"] for r in frame_scores]),
        "R3": _mean([r["R3_continuity"] for r in frame_scores]),
        "R4": _mean([r["R4_landmarks"] for r in frame_scores]),
        "R5": _mean([r["R5_lead"] for r in frame_scores]),
        "overall": _mean([r["mean_all_auto"] for r in frame_scores]),
    }
    zero_crit_frames = sum(
        1
        for r in frame_scores
        if min(r["R1_previs"], r["R2_stamp"], r["R3_continuity"], r["R4_landmarks"], r["R5_lead"])
        == 0
    )
    n = max(len(frame_scores), 1)
    pass_bar = means["overall"] >= 1.5 and (zero_crit_frames / n) <= 0.2

    return {
        "schemaVersion": 1,
        "scoredAt": datetime.now(timezone.utc).isoformat(),
        "projectDir": str(project_dir),
        "frameCount": len(frame_scores),
        "means": means,
        "zeroCriterionFrameCount": zero_crit_frames,
        "passBar": pass_bar,
        "passRule": "mean>=1.5 and <=20% frames with any criterion at 0",
        "frames": frame_scores,
        "r3ByLocation": r3_by_loc,
        "groundingSummary": grounding_summary,
        "manualR6R7": {
            "note": "Photoreal fulfill (R6) and identity separation (R7) require Phase 5 images + human/vision review",
            "R6": None,
            "R7": None,
        },
    }


def _mean(vals: list[float]) -> float:
    if not vals:
        return 0.0
    return round(sum(vals) / len(vals), 3)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", required=True, type=Path)
    ap.add_argument("--write-grounding", action="store_true")
    ap.add_argument("--score", action="store_true", default=True)
    ap.add_argument("--max-frames", type=int, default=40)
    ap.add_argument(
        "--generate-images",
        action="store_true",
        help="After scoring, run real nano-banana stills for up to --image-frames "
        "(requires REPLICATE_API_TOKEN). Writes frames/grounding_eval/*.",
    )
    ap.add_argument(
        "--image-frames",
        type=int,
        default=3,
        help="How many frames to image-generate when --generate-images (default 3).",
    )
    args = ap.parse_args()

    project_dir = args.project_dir.resolve()
    if not project_dir.is_dir():
        print(f"FAIL: project dir missing: {project_dir}", file=sys.stderr)
        return 2

    os.environ.setdefault("MORPHEUSWIRE_SPATIAL_BACKEND", "native3d")
    os.environ.setdefault("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")

    from pipeline.graph.store import GraphStore
    from pipeline.spatial.native_provider import native3d_health

    health = native3d_health()
    print("native_health", json.dumps(health))

    store = GraphStore(project_dir)
    if not store.exists():
        print("FAIL: no narrative graph", file=sys.stderr)
        return 2
    graph = store.load()

    grounding_summary = None
    if args.write_grounding:
        from pipeline.spatial.grounding_pipeline import run_native_grounding

        grounding_summary = run_native_grounding(
            project_dir,
            graph=graph,
            max_frames=args.max_frames,
            save_graph=True,
        )
        print(
            "grounding",
            json.dumps(
                {
                    "ok": grounding_summary.get("ok"),
                    "written": grounding_summary.get("written"),
                    "errors": (grounding_summary.get("errors") or [])[:8],
                    "frames": [
                        {
                            "id": f.get("frame_id"),
                            "ok": f.get("ok"),
                            "err": (f.get("errors") or [])[:2],
                        }
                        for f in (grounding_summary.get("frames") or [])[:12]
                    ],
                },
                indent=2,
            ),
        )
        # reload
        graph = store.load()

    report = None
    if args.score:
        report = score_project(
            project_dir,
            graph,
            grounding_summary,
            max_frames=args.max_frames,
        )
        out = project_dir / "spatial" / "rubric_report.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("rubric_means", json.dumps(report["means"]))
        print("pass_bar", report["passBar"])
        print("wrote", out)

        central = os.getenv("CENTRAL_DOCS_DIR") or r"C:\Users\Nikoles\Dropbox\01-Central-Docs"
        log_dir = Path(central) / "morpheuse-wire" / "logs"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            cpath = log_dir / f"{stamp}_mapcog_grounding_rubric.json"
            cpath.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print("central", cpath)
        except Exception as exc:
            print("central write skip", exc)

    if args.generate_images:
        # Real image model validation (R6/R7 materials) — never claim success from rubric alone.
        from scripts.validation.run_spatial_grounding_image_eval import main as image_eval_main

        # Re-invoke as argv so dotenv + assemble + generate share one path.
        frame_ids = []
        if report and report.get("frames"):
            frame_ids = [str(r.get("frame_id")) for r in report["frames"][: max(1, args.image_frames)]]
        argv = [
            "run_spatial_grounding_image_eval.py",
            "--project-dir",
            str(project_dir),
            "--max-frames",
            str(max(1, args.image_frames)),
        ]
        if frame_ids:
            argv.extend(["--frame-ids", ",".join(frame_ids)])
        print("image_eval starting", {"frames": frame_ids or args.image_frames})
        old = sys.argv
        try:
            sys.argv = argv
            img_rc = image_eval_main()
        finally:
            sys.argv = old
        print("image_eval_rc", img_rc)
        if img_rc != 0 and (report is None or report.get("passBar")):
            return img_rc

    return 0 if (report is None or report.get("passBar") or (grounding_summary or {}).get("ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
