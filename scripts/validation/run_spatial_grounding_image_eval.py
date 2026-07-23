#!/usr/bin/env python3
"""Generate real Phase-5-style stills from packaged native3d grounding refs.

Validates R6/R7 with actual image model output (not rubric-only).

Writes under project::

    frames/grounding_eval/{frame_id}_gen.png
    frames/grounding_eval/{frame_id}_side_by_side.png
    frames/grounding_eval/{frame_id}_eval.json
    frames/grounding_eval/SUMMARY.md

And optionally Central-Docs morpheuse-wire/logs/<stamp>_spatial_rd_image_eval.md

Usage::

    set MORPHEUSWIRE_SPATIAL_BACKEND=native3d
    set MORPHEUSWIRE_NATIVE3D_REQUIRED=1
    # REPLICATE_API_TOKEN required (from .env.local)
    venv\\Scripts\\python.exe scripts\\validation\\run_spatial_grounding_image_eval.py ^
      --project-dir %USERPROFILE%\\.morpheuswire-local-data\\projects\\<id> ^
      --frame-ids f_001,f_002,f_003 --write-grounding
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv() -> None:
    for name in (".env.local", ".env"):
        p = ROOT / name
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def _safe(fid: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in fid)


def _stitch_side_by_side(cam_path: Path, gen_path: Path, out_path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    cam = Image.open(cam_path).convert("RGB")
    gen = Image.open(gen_path).convert("RGB")
    # Match heights
    h = 480
    cam = cam.resize((int(cam.width * h / cam.height), h))
    gen = gen.resize((int(gen.width * h / gen.height), h))
    bar = 36
    gap = 8
    w = cam.width + gen.width + gap
    sheet = Image.new("RGB", (w, h + bar), (18, 18, 22))
    sheet.paste(cam, (0, bar))
    sheet.paste(gen, (cam.width + gap, bar))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    draw.text((8, 10), f"PREVIS cam  |  {cam_path.name}", fill=(255, 220, 80), font=font)
    draw.text(
        (cam.width + gap + 8, 10),
        f"GENERATED  |  {gen_path.name}",
        fill=(120, 220, 255),
        font=font,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)


async def _generate_one(
    *,
    project_dir: Path,
    frame_id: str,
    prompt: str,
    ref_paths: list[Path],
    out_path: Path,
) -> dict:
    from pipeline.handlers.frame import FrameHandler, FrameInput

    token = (os.getenv("REPLICATE_API_TOKEN") or "").strip()
    if not token:
        return {"ok": False, "error": "REPLICATE_API_TOKEN not set"}

    handler = FrameHandler(replicate_token=token)
    try:
        # Write into a temp-ish subdir then copy — FrameHandler uses
        # frames/composed via frame_image_path; we force output by putting
        # result where we want after success.
        result = await handler.generate(
            FrameInput(
                frame_id=frame_id,
                prompt=prompt,
                reference_images=ref_paths,
                output_dir=project_dir,
                output_format="png",
                run_id=f"spatial_rd_{int(time.time())}",
                phase="spatial_grounding_eval",
            )
        )
    finally:
        await handler.close()

    if not result.success:
        return {
            "ok": False,
            "error": result.error or "generate failed",
            "model": getattr(result, "model_used", ""),
        }

    src = Path(result.image_path) if result.image_path else None
    if src and src.is_file():
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(src.read_bytes())
    return {
        "ok": bool(out_path.is_file()),
        "model": result.model_used,
        "elapsed_s": result.elapsed_s,
        "composed_path": str(src) if src else None,
        "eval_path": str(out_path),
        "refs_used": list(getattr(result, "refs_used", None) or [str(p) for p in ref_paths]),
        "downshifted": bool(getattr(result, "downshifted", False)),
    }


def _resolve_refs(project_dir: Path, assembled: dict) -> list[Path]:
    refs: list[Path] = []
    for raw in assembled.get("reference_images") or []:
        p = Path(str(raw))
        if not p.is_absolute():
            p = project_dir / p
        if p.is_file():
            refs.append(p)
    return refs


def main() -> int:
    _load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", required=True, type=Path)
    ap.add_argument("--frame-ids", default="", help="Comma-separated; default first 3 grounded")
    ap.add_argument("--write-grounding", action="store_true")
    ap.add_argument("--max-frames", type=int, default=3)
    args = ap.parse_args()

    project_dir = args.project_dir.resolve()
    if not project_dir.is_dir():
        print(f"FAIL: missing project {project_dir}", file=sys.stderr)
        return 2

    os.environ.setdefault("MORPHEUSWIRE_SPATIAL_BACKEND", "native3d")
    os.environ.setdefault("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")

    from pipeline.graph.store import GraphStore
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    store = GraphStore(project_dir)
    if not store.exists():
        print("FAIL: no narrative graph", file=sys.stderr)
        return 2
    graph = store.load()

    if args.write_grounding:
        from pipeline.spatial.grounding_pipeline import run_native_grounding

        summary = run_native_grounding(
            project_dir, graph=graph, max_frames=max(args.max_frames, 12), save_graph=True
        )
        print("grounding", json.dumps({"ok": summary.get("ok"), "written": summary.get("written")}))
        graph = store.load()

    gdir = project_dir / "frames" / "grounding"
    eval_dir = project_dir / "frames" / "grounding_eval"
    eval_dir.mkdir(parents=True, exist_ok=True)

    if args.frame_ids.strip():
        frame_ids = [x.strip() for x in args.frame_ids.split(",") if x.strip()]
    else:
        packs = sorted(gdir.glob("*_pack.json"))
        frame_ids = []
        for pack in packs:
            try:
                fid = json.loads(pack.read_text(encoding="utf-8")).get("frame_id")
            except Exception:
                fid = None
            if fid:
                frame_ids.append(str(fid))
        frame_ids = frame_ids[: max(1, args.max_frames)]

    rows: list[dict] = []
    for frame_id in frame_ids:
        safe = _safe(frame_id)
        cam = gdir / f"{safe}_cam.png"
        if not cam.is_file():
            cam = gdir / f"{frame_id}_cam.png"
        lead_p = gdir / f"{safe}_lead_instruction.txt"
        if not lead_p.is_file():
            lead_p = gdir / f"{frame_id}_lead_instruction.txt"
        pack_p = gdir / f"{safe}_pack.json"
        if not pack_p.is_file():
            pack_p = gdir / f"{frame_id}_pack.json"

        assembled = assemble_image_prompt(graph, frame_id, project_dir=project_dir) or {}
        prompt = str(assembled.get("prompt") or "").strip()
        if lead_p.is_file():
            lead = lead_p.read_text(encoding="utf-8")
            if lead and lead not in prompt:
                prompt = lead + "\n\n" + prompt

        refs = _resolve_refs(project_dir, assembled)
        # Guarantee cam previs is first if present on disk
        if cam.is_file():
            refs = [cam] + [r for r in refs if r.resolve() != cam.resolve()]

        out_gen = eval_dir / f"{safe}_gen.png"
        out_sbs = eval_dir / f"{safe}_side_by_side.png"
        out_json = eval_dir / f"{safe}_eval.json"

        print(
            f"generate {frame_id}: refs={len(refs)} cam={'yes' if cam.is_file() else 'no'} "
            f"prompt_chars={len(prompt)}"
        )
        t0 = time.time()
        gen = asyncio.run(
            _generate_one(
                project_dir=project_dir,
                frame_id=frame_id,
                prompt=prompt or "Live-action film still; keep camera angle and room layout from previs.",
                ref_paths=refs[:8],
                out_path=out_gen,
            )
        )
        gen["elapsed_wall_s"] = round(time.time() - t0, 2)
        if gen.get("ok") and cam.is_file() and out_gen.is_file():
            try:
                _stitch_side_by_side(cam, out_gen, out_sbs)
                gen["side_by_side"] = str(out_sbs)
            except Exception as exc:  # noqa: BLE001
                gen["side_by_side_error"] = f"{type(exc).__name__}: {exc}"

        row = {
            "frame_id": frame_id,
            "cam_path": str(cam) if cam.is_file() else None,
            "cam_bytes": cam.stat().st_size if cam.is_file() else 0,
            "gen_path": str(out_gen) if out_gen.is_file() else None,
            "gen_bytes": out_gen.stat().st_size if out_gen.is_file() else 0,
            "ref_count": len(refs),
            "ref_names": [p.name for p in refs[:8]],
            "lead_present": lead_p.is_file(),
            "pack": str(pack_p) if pack_p.is_file() else None,
            "generate": gen,
            "R6_layout_angle_match": None,  # human/vision
            "R7_identity_vs_invent": None,
            "note": "Score R6/R7 0-2 by comparing side_by_side PNG (previs vs gen).",
        }
        out_json.write_text(json.dumps(row, indent=2), encoding="utf-8")
        rows.append(row)
        print("  result", json.dumps({k: gen.get(k) for k in ("ok", "model", "error", "elapsed_s", "eval_path")}))

    summary = {
        "schemaVersion": 1,
        "scoredAt": datetime.now(timezone.utc).isoformat(),
        "projectDir": str(project_dir),
        "frameCount": len(rows),
        "okCount": sum(1 for r in rows if (r.get("generate") or {}).get("ok")),
        "frames": rows,
        "paths": {
            "grounding": str(gdir),
            "grounding_eval": str(eval_dir),
            "composed": str(project_dir / "frames" / "composed"),
            "rubric": str(project_dir / "spatial" / "rubric_report.json"),
            "acts": str(project_dir / "spatial" / "acts"),
        },
    }
    (eval_dir / "SUMMARY.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md_lines = [
        "# Spatial grounding image eval",
        "",
        f"- Project: `{project_dir.name}`",
        f"- Frames: {summary['frameCount']}  ok: {summary['okCount']}",
        f"- Grounding: `{gdir}`",
        f"- Eval out: `{eval_dir}`",
        "",
        "| Frame | Cam KB | Gen KB | Model | Refs | Side-by-side |",
        "|-------|--------|--------|-------|------|--------------|",
    ]
    for r in rows:
        g = r.get("generate") or {}
        md_lines.append(
            f"| {r['frame_id']} | {round((r.get('cam_bytes') or 0)/1024,1)} | "
            f"{round((r.get('gen_bytes') or 0)/1024,1)} | {g.get('model') or g.get('error')} | "
            f"{r.get('ref_count')} | `{Path(g.get('side_by_side') or '').name}` |"
        )
    md_lines.extend(
        [
            "",
            "## Paths cheat-sheet",
            "",
            f"- Previs cam/plan: `{project_dir / 'frames' / 'grounding'}`",
            f"- Phase5 composed (handler default): `{project_dir / 'frames' / 'composed'}`",
            f"- This eval gens + side-by-side: `{eval_dir}`",
            f"- Act frames: `{project_dir / 'spatial' / 'acts'}`",
            f"- Rubric JSON: `{project_dir / 'spatial' / 'rubric_report.json'}`",
            "",
            "## Manual R6/R7",
            "",
            "Open each `*_side_by_side.png`. Score 0–2:",
            "- **R6** layout/angle match to previs",
            "- **R7** identity from cast refs; background not reinvented",
            "",
        ]
    )
    (eval_dir / "SUMMARY.md").write_text("\n".join(md_lines), encoding="utf-8")
    print("wrote", eval_dir / "SUMMARY.md")

    central = os.getenv("CENTRAL_DOCS_DIR") or r"C:\Users\Nikoles\Dropbox\01-Central-Docs"
    log_dir = Path(central) / "morpheuse-wire" / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        cpath = log_dir / f"{stamp}_spatial_rd_image_eval.md"
        cpath.write_text("\n".join(md_lines) + "\n\n```json\n" + json.dumps(summary, indent=2)[:12000] + "\n```\n", encoding="utf-8")
        print("central", cpath)
    except Exception as exc:
        print("central skip", exc)

    return 0 if summary["okCount"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
