#!/usr/bin/env python3
"""Tune location grid controls on a small sample (locations + 12 frames).

Defaults (best-balance starting point):
  MORPHEUSWIRE_LOCATION_GRID_MODE=shot_spectrum_3x3
  MORPHEUSWIRE_LOCATION_PREVIS=solid_lit

Usage (from repo root, venv active, .env loaded):
  python scripts/tune_location_spectrum_12frames.py \\
    --source-project interknotted_ep1_bench_20260710-145153

Creates a unique project copy under MORPHEUSWIRE_PROJECTS_ROOT, regenerates
the stuck Earth locations (+ one Lyran control) with spectrum+previs, then
composes 12 frames that exercise close/wide/mid sampling.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv_files() -> None:
    for name in (".env", ".env.local"):
        path = ROOT / name
        if not path.exists():
            continue
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


# Target locations: 5 stuck Earth + 1 correct-domain Lyran control
LOCATION_IDS = [
    "loc_observatory_control_room",
    "loc_tailor_shop_work_area",
    "loc_market_district_takoyaki_stand",
    "loc_news_studio_desk",
    "loc_hotel_lyra_room",
    "loc_starlight_weaver_docking_ramp",
]

# 12 frames: 2 per location when possible, mixed shot prose for spectrum keys
FRAME_PICK_PLAN: list[tuple[str, str]] = [
    # (frame_id preference, location_id) — frame_id may be empty → first match
    ("f_001", "loc_observatory_control_room"),  # medium close-up
    ("f_003", "loc_observatory_control_room"),  # profile close-up
    ("f_032", "loc_tailor_shop_work_area"),  # medium
    ("f_033", "loc_tailor_shop_work_area"),
    ("f_008", "loc_news_studio_desk"),  # wide establishing
    ("f_010", "loc_news_studio_desk"),
    ("f_095", "loc_market_district_takoyaki_stand"),
    ("f_096", "loc_market_district_takoyaki_stand"),
    ("f_077", "loc_hotel_lyra_room"),
    ("f_078", "loc_hotel_lyra_room"),
    ("f_046", "loc_starlight_weaver_docking_ramp"),
    ("f_047", "loc_starlight_weaver_docking_ramp"),
]


def _default_projects_root() -> Path:
    return Path(
        os.environ.get("MORPHEUSWIRE_PROJECTS_ROOT")
        or (Path.home() / ".morpheuswire-local-data" / "projects")
    )


def _copy_project(src: Path, dst: Path) -> None:
    if dst.exists():
        raise SystemExit(f"tune project already exists: {dst}")
    # Copy essentials; skip bulky composed frames / video / logs
    ignore = shutil.ignore_patterns(
        "logs",
        "_spectrum_rd",
        "__pycache__",
        "*.mp4",
        "*.webm",
        "composed",
        "qc",
        "blocking",
    )
    shutil.copytree(src, dst, ignore=ignore)
    # Ensure output dirs exist
    for sub in (
        "locations/primary",
        "locations/variants",
        "locations/prompts",
        "frames/composed",
        "frames/prompts",
        "reports",
    ):
        (dst / sub).mkdir(parents=True, exist_ok=True)


def _pick_frames(graph) -> list[str]:
    frames = getattr(graph, "frames", {}) or {}
    order = list(getattr(graph, "frame_order", None) or [])
    if not order and isinstance(frames, dict):
        order = sorted(frames.keys())

    picked: list[str] = []
    used: set[str] = set()

    def _add(fid: str) -> None:
        if fid and fid in frames and fid not in used:
            picked.append(fid)
            used.add(fid)

    for prefer_id, loc_id in FRAME_PICK_PLAN:
        if prefer_id and prefer_id in frames:
            fr = frames[prefer_id]
            if str(getattr(fr, "location_id", "") or "") == loc_id or not loc_id:
                _add(prefer_id)
                continue
        # first frame at location not yet picked
        for fid in order:
            fr = frames.get(fid)
            if fr is None:
                continue
            if str(getattr(fr, "location_id", "") or "") != loc_id:
                continue
            if fid in used:
                continue
            _add(fid)
            break

    # pad to 12 from remaining preferred locations
    wanted_locs = {loc for _, loc in FRAME_PICK_PLAN}
    for fid in order:
        if len(picked) >= 12:
            break
        fr = frames.get(fid)
        if fr is None:
            continue
        if str(getattr(fr, "location_id", "") or "") not in wanted_locs:
            continue
        _add(fid)

    return picked[:12]


async def _regen_location(project_dir: Path, graph, location_id: str, token: str, xai: str) -> dict:
    from pipeline.graph.prompt_assembler import assemble_location_prompt
    from pipeline.handlers.location_grid import (
        LocationGridHandler,
        extract_location_variants,
        location_grid_mode,
        location_previs_enabled,
    )
    from pipeline.handlers.models import LocationGridInput
    from media.paths import location_primary_path

    payload = assemble_location_prompt(graph, location_id)
    prompt_path = project_dir / "locations" / "prompts" / f"{location_id}_location.json"
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Wipe old cardinal cells so we don't mix modes
    variants_dir = project_dir / "locations" / "variants"
    if variants_dir.exists():
        for p in variants_dir.glob(f"{location_id}_*"):
            try:
                p.unlink()
            except OSError:
                pass
        side = variants_dir / f"{location_id}.grid.json"
        if side.exists():
            side.unlink()

    primary = project_dir / location_primary_path(location_id)
    if primary.exists():
        primary.unlink()

    handler = LocationGridHandler(replicate_token=token, xai_key=xai or None)
    t0 = time.monotonic()
    try:
        result = await handler.generate(
            LocationGridInput(
                location_id=location_id,
                prompt=str(payload.get("prompt") or ""),
                template_type=str(payload.get("template_type") or "interior"),
                media_style="",
                output_dir=project_dir,
                cardinal_views=payload.get("cardinal_views"),
                location_seed=payload.get("location_seed"),
                floorplan=payload.get("floorplan"),
                root_floorplan=payload.get("root_floorplan"),
                sub_anchor=payload.get("sub_anchor"),
                phase="tune_locations",
            )
        )
    finally:
        await handler.close()

    out: dict = {
        "location_id": location_id,
        "success": bool(result.success),
        "error": result.error,
        "model": result.model_used,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "grid_mode": location_grid_mode(str(payload.get("template_type") or "")),
        "previs": location_previs_enabled(),
        "domain_prompt_snip": (payload.get("prompt") or "")[:280],
    }
    if not result.success or not result.image_path:
        return out

    # Canonical primary path + re-cut variants from primary depth
    primary.parent.mkdir(parents=True, exist_ok=True)
    src = Path(result.image_path)
    if src.resolve() != primary.resolve():
        shutil.copy2(src, primary)
    cells = extract_location_variants(primary, location_id)
    out["primary"] = str(primary.relative_to(project_dir))
    out["cells"] = sorted(cells.keys())
    out["cell_count"] = len(cells)
    # rough previs path if present
    rough = project_dir / "locations" / f"rough_location_{location_id}_grid.png"
    out["rough_previs"] = rough.exists()
    if rough.exists():
        out["rough_path"] = str(rough.relative_to(project_dir))
        try:
            from PIL import Image

            with Image.open(rough) as im:
                out["rough_size"] = list(im.size)
        except Exception:
            pass
    try:
        from PIL import Image

        with Image.open(primary) as im:
            out["primary_size"] = list(im.size)
    except Exception:
        pass
    return out


async def _regen_frame(project_dir: Path, graph, frame_id: str, token: str, xai: str) -> dict:
    from pipeline.graph.prompt_assembler import assemble_frame_prompt
    from pipeline.handlers.frame import FrameHandler
    from pipeline.handlers.location_grid import resolve_frame_shot_spectrum_key
    from pipeline.handlers.models import FrameInput
    from media.paths import frame_image_path, location_variant_path

    frame = graph.frames.get(frame_id)
    shot_key = resolve_frame_shot_spectrum_key(frame)
    loc_id = str(getattr(frame, "location_id", "") or "")

    prompt_data = assemble_frame_prompt(graph, frame_id, project_dir=project_dir)
    # Prefer spectrum location cell when present, but NEVER drop camera-POV
    # previs (frames/grounding/*_cam.png) — that plate is the spatial authority.
    spectrum_rel = location_variant_path(loc_id, shot_key) if loc_id else ""
    spectrum_abs = project_dir / spectrum_rel if spectrum_rel else None
    refs = list(prompt_data.get("reference_images") or [])
    if spectrum_abs is not None and spectrum_abs.exists():
        rel = spectrum_rel.replace("\\", "/")
        kept: list[str] = []
        for r in refs:
            rs = str(r).replace("\\", "/")
            # Keep POV/cam grounding + cast/prop; replace only location stills
            if "locations/" in rs:
                continue
            kept.append(r)
        # Ensure spectrum location cell is last among location slots
        if rel not in [str(x).replace("\\", "/") for x in kept]:
            kept.append(rel)
        prompt_data["reference_images"] = kept
        prompt_data["location_shot_key"] = shot_key
    # Hard assert: if a cam plate exists on disk, it must be in the pack
    cam = project_dir / "frames" / "grounding" / f"{frame_id}_cam.png"
    if cam.exists():
        cam_rel = f"frames/grounding/{frame_id}_cam.png"
        cur = [str(x).replace("\\", "/") for x in (prompt_data.get("reference_images") or [])]
        if cam_rel not in cur:
            prompt_data["reference_images"] = [cam_rel] + list(
                prompt_data.get("reference_images") or []
            )

    prompt_path = project_dir / "frames" / "prompts" / f"{frame_id}_image.json"
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(json.dumps(prompt_data, indent=2, ensure_ascii=False), encoding="utf-8")

    out_rel = frame_image_path(frame_id)
    out_abs = project_dir / out_rel
    if out_abs.exists():
        out_abs.unlink()

    handler = FrameHandler(replicate_token=token, xai_key=xai or None)
    t0 = time.monotonic()
    try:
        # FrameHandler writes under output_dir / frame_image_path
        result = await handler.generate(
            FrameInput(
                frame_id=frame_id,
                prompt=str(prompt_data.get("prompt") or ""),
                reference_images=[
                    str(project_dir / r) if not os.path.isabs(str(r)) else str(r)
                    for r in (prompt_data.get("reference_images") or [])
                ],
                output_dir=project_dir,
                phase="tune_frames",
            )
        )
    finally:
        await handler.close()

    info = {
        "frame_id": frame_id,
        "location_id": loc_id,
        "shot_key": shot_key,
        "shot_description": str(getattr(frame, "shot_description", "") or "")[:120],
        "camera_facing": str(getattr(frame, "camera_facing", "") or ""),
        "success": bool(result.success),
        "error": result.error,
        "model": result.model_used,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "spectrum_ref_present": bool(spectrum_abs and spectrum_abs.exists()),
        "spectrum_ref": spectrum_rel,
        "ref_count": len(prompt_data.get("reference_images") or []),
    }
    if result.success and result.image_path:
        info["image"] = str(Path(result.image_path).relative_to(project_dir)) if Path(result.image_path).is_relative_to(project_dir) else str(result.image_path)
    return info


async def main_async(args: argparse.Namespace) -> int:
    _load_dotenv_files()

    # Control variables — best balance defaults (overridable via CLI/env)
    os.environ["MORPHEUSWIRE_LOCATION_GRID_MODE"] = args.grid_mode
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS"] = args.previs
    # Keep scene construction bypassed for solid-lit seed path (no Chromium)
    os.environ.setdefault("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")

    projects_root = _default_projects_root()
    src = projects_root / args.source_project
    if not src.exists():
        raise SystemExit(f"source project not found: {src}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tune_name = args.tune_name or f"interknotted_ep1_tune_spectrum_{stamp}"
    dst = projects_root / tune_name
    print(f"[tune] copying {src.name} -> {dst.name}", flush=True)
    _copy_project(src, dst)

    token = (os.environ.get("REPLICATE_API_TOKEN") or "").strip()
    if not token:
        raise SystemExit("REPLICATE_API_TOKEN missing — load .env")
    xai = (os.environ.get("XAI_API_KEY") or os.environ.get("GROK_API_KEY") or "").strip()

    from pipeline.graph.store import GraphStore

    store = GraphStore(dst)
    graph = store.load()

    report: dict = {
        "tune_project": tune_name,
        "source_project": args.source_project,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "controls": {
            "grid_mode": args.grid_mode,
            "previs": args.previs,
            "frame_pointer": "resolve_frame_shot_spectrum_key",
        },
        "locations": [],
        "frames": [],
    }

    print(f"[tune] grid_mode={args.grid_mode} previs={args.previs}", flush=True)
    print(f"[tune] regenerating {len(LOCATION_IDS)} locations...", flush=True)
    for lid in LOCATION_IDS:
        print(f"  location {lid}...", flush=True)
        try:
            info = await _regen_location(dst, graph, lid, token, xai)
        except Exception as exc:  # noqa: BLE001
            info = {"location_id": lid, "success": False, "error": f"{type(exc).__name__}: {exc}"}
        report["locations"].append(info)
        print(
            f"    -> success={info.get('success')} cells={info.get('cell_count')} "
            f"rough={info.get('rough_previs')} err={info.get('error')}",
            flush=True,
        )

    frame_ids = _pick_frames(graph)
    print(f"[tune] regenerating {len(frame_ids)} frames: {frame_ids}", flush=True)
    for fid in frame_ids:
        print(f"  frame {fid}...", flush=True)
        try:
            info = await _regen_frame(dst, graph, fid, token, xai)
        except Exception as exc:  # noqa: BLE001
            info = {"frame_id": fid, "success": False, "error": f"{type(exc).__name__}: {exc}"}
        report["frames"].append(info)
        print(
            f"    -> success={info.get('success')} shot_key={info.get('shot_key')} "
            f"loc={info.get('location_id')} err={info.get('error')}",
            flush=True,
        )

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["location_ok"] = sum(1 for x in report["locations"] if x.get("success"))
    report["frame_ok"] = sum(1 for x in report["frames"] if x.get("success"))

    rep_path = dst / "reports" / f"tune_spectrum_{stamp}.json"
    rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Central-Docs summary
    central = Path(
        os.environ.get("CENTRAL_DOCS_DIR")
        or r"C:\Users\Nikoles\Dropbox\01-Central-Docs"
    ) / "morpheuse-wire" / "logs"
    central.mkdir(parents=True, exist_ok=True)
    central_path = central / f"{stamp}_TUNE_SPECTRUM_12FRAMES.md"
    lines = [
        f"# Tune spectrum 12-frame sample — {tune_name}",
        "",
        f"- Source: `{args.source_project}`",
        f"- Controls: grid=`{args.grid_mode}` previs=`{args.previs}` pointer=shot spectrum",
        f"- Locations OK: {report['location_ok']}/{len(report['locations'])}",
        f"- Frames OK: {report['frame_ok']}/{len(report['frames'])}",
        f"- Report JSON: `{rep_path}`",
        "",
        "## Locations",
    ]
    for loc in report["locations"]:
        lines.append(
            f"- `{loc.get('location_id')}` success={loc.get('success')} "
            f"cells={loc.get('cell_count')} size={loc.get('primary_size')} "
            f"rough={loc.get('rough_previs')} rough_size={loc.get('rough_size')}"
        )
        if loc.get("error"):
            lines.append(f"  - error: {loc['error']}")
    lines.append("")
    lines.append("## Frames")
    for fr in report["frames"]:
        lines.append(
            f"- `{fr.get('frame_id')}` loc=`{fr.get('location_id')}` "
            f"shot_key=`{fr.get('shot_key')}` success={fr.get('success')} "
            f"spectrum_ref={fr.get('spectrum_ref_present')}"
        )
        if fr.get("error"):
            lines.append(f"  - error: {fr['error']}")
    central_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[tune] wrote {rep_path}", flush=True)
    print(f"[tune] wrote {central_path}", flush=True)
    print(f"[tune] project: {dst}", flush=True)
    return 0 if report["location_ok"] >= 4 and report["frame_ok"] >= 8 else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--source-project",
        default="interknotted_ep1_bench_20260710-145153",
    )
    ap.add_argument("--tune-name", default="")
    ap.add_argument(
        "--grid-mode",
        default=os.environ.get("MORPHEUSWIRE_LOCATION_GRID_MODE") or "shot_spectrum_3x3",
        choices=["shot_spectrum_3x3", "cardinal_2x2"],
    )
    ap.add_argument(
        "--previs",
        default=os.environ.get("MORPHEUSWIRE_LOCATION_PREVIS") or "solid_lit",
        choices=["solid_lit", "off"],
    )
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
