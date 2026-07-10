#!/usr/bin/env python3
"""Sliced A/B: does dense text fight solid-lit previs on location grids?

Variants per location:
  A  full   + solid_lit   (baseline — long prose + skeleton)
  B  skeleton_first + solid_lit  (short materials text; skeleton is authority)
  C  slim   + solid_lit   (short text + soft skeleton hint)
  D  slim   + previs off  (short text only — does previs help?)
  E  full   + previs off  (long text only — worst spatial control?)

Writes under:
  <source>/_prompt_ab/<variant>/<location_id>.png
  + prompt text + rough previs copy for side-by-side.

Usage:
  python scripts/tune_location_prompt_ab.py \\
    --project interknotted_ep1_tune_spectrum_20260710-161129 \\
    --locations loc_observatory_control_room,loc_tailor_shop_work_area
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


VARIANTS = [
    # (id, density, previs, use_slim_base)
    ("A_full_previs", "full", "solid_lit", False),
    ("B_skeleton_first", "skeleton_first", "solid_lit", True),
    ("C_slim_previs", "slim", "solid_lit", True),
    ("D_slim_noprevis", "slim", "off", True),
    ("E_full_noprevis", "full", "off", False),
]


def _load_dotenv() -> None:
    for name in (".env", ".env.local"):
        path = ROOT / name
        if not path.exists():
            continue
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def _projects_root() -> Path:
    return Path(
        os.environ.get("MORPHEUSWIRE_PROJECTS_ROOT")
        or (Path.home() / ".morpheuswire-local-data" / "projects")
    )


def _world_snip_from_full(full_prompt: str) -> str:
    # Keep domain lock fragment if present
    marker = "World and period lock"
    if marker in full_prompt:
        chunk = full_prompt.split(marker, 1)[1]
        # first sentence-ish
        return (marker + chunk)[:260].rsplit(".", 1)[0] + "."
    if "FORBIDDEN" in full_prompt:
        i = full_prompt.find("FORBIDDEN")
        return full_prompt[max(0, i - 80) : i + 180]
    return ""


async def _gen_one(
    *,
    project_dir: Path,
    location_id: str,
    variant_id: str,
    density: str,
    previs: str,
    use_slim_base: bool,
    full_payload: dict,
    token: str,
    xai: str,
    out_root: Path,
) -> dict:
    from pipeline.handlers.location_grid import (
        LocationGridHandler,
        build_spectrum_grid_prompt,
        location_prompt_density,
        slim_location_base_prompt,
    )
    from pipeline.handlers.models import LocationGridInput

    os.environ["MORPHEUSWIRE_LOCATION_GRID_MODE"] = "shot_spectrum_3x3"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS"] = previs
    os.environ["MORPHEUSWIRE_LOCATION_PROMPT_DENSITY"] = density

    seed = full_payload.get("location_seed") if isinstance(full_payload.get("location_seed"), dict) else {}
    full_base = str(full_payload.get("prompt") or "")
    if use_slim_base:
        base = slim_location_base_prompt(
            location_id=location_id,
            location_seed=seed,
            world_lock_snip=_world_snip_from_full(full_base),
            name=str(seed.get("name") or location_id),
        )
    else:
        base = full_base

    variant_dir = out_root / variant_id
    variant_dir.mkdir(parents=True, exist_ok=True)
    work = variant_dir / "_work" / location_id
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    # Dry-build expected grid prompt (pre-gen) for audit — rough path unknown yet
    preview_prompt = build_spectrum_grid_prompt(
        base,
        rough_grid_path="PLACEHOLDER" if previs != "off" else None,
        location_id=location_id,
        location_seed=seed,
        cardinal_views=full_payload.get("cardinal_views") if density == "full" else None,
        prompt_density=density,
    )
    (variant_dir / f"{location_id}_prompt_preview.txt").write_text(
        preview_prompt, encoding="utf-8"
    )
    (variant_dir / f"{location_id}_base.txt").write_text(base, encoding="utf-8")
    meta = {
        "variant": variant_id,
        "density": density,
        "previs": previs,
        "use_slim_base": use_slim_base,
        "base_chars": len(base),
        "preview_grid_prompt_chars": len(preview_prompt),
        "location_id": location_id,
        "env_density": location_prompt_density(),
    }

    handler = LocationGridHandler(replicate_token=token, xai_key=xai or None)
    t0 = time.monotonic()
    try:
        result = await handler.generate(
            LocationGridInput(
                location_id=location_id,
                prompt=base,
                template_type=str(full_payload.get("template_type") or "interior"),
                output_dir=work,
                cardinal_views=full_payload.get("cardinal_views") if density == "full" else None,
                location_seed=seed,
                floorplan=full_payload.get("floorplan"),
                root_floorplan=full_payload.get("root_floorplan"),
                sub_anchor=full_payload.get("sub_anchor"),
                phase=f"ab_{variant_id}",
            )
        )
    finally:
        await handler.close()

    meta["success"] = bool(result.success)
    meta["error"] = result.error
    meta["model"] = result.model_used
    meta["elapsed_s"] = round(time.monotonic() - t0, 2)

    # Collect artifacts
    if result.success and result.image_path:
        src = Path(result.image_path)
        dest = variant_dir / f"{location_id}.png"
        shutil.copy2(src, dest)
        meta["image"] = str(dest.relative_to(out_root))
        try:
            from PIL import Image

            with Image.open(dest) as im:
                meta["size"] = list(im.size)
        except Exception:
            pass
    rough = work / "locations" / f"rough_location_{location_id}_grid.png"
    if rough.exists():
        rdest = variant_dir / f"{location_id}_rough.png"
        shutil.copy2(rough, rdest)
        meta["rough"] = str(rdest.relative_to(out_root))
        meta["had_rough"] = True
    else:
        meta["had_rough"] = False

    (variant_dir / f"{location_id}_meta.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )
    # cleanup work tree to save disk
    shutil.rmtree(work, ignore_errors=True)
    return meta


async def main_async(args: argparse.Namespace) -> int:
    _load_dotenv()
    projects = _projects_root()
    project_dir = projects / args.project
    if not project_dir.exists():
        raise SystemExit(f"project not found: {project_dir}")

    token = (os.environ.get("REPLICATE_API_TOKEN") or "").strip()
    if not token:
        raise SystemExit("REPLICATE_API_TOKEN missing")
    xai = (os.environ.get("XAI_API_KEY") or os.environ.get("GROK_API_KEY") or "").strip()

    locs = [x.strip() for x in args.locations.split(",") if x.strip()]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_root = project_dir / "_prompt_ab" / stamp
    out_root.mkdir(parents=True, exist_ok=True)

    # Prefer graph-assembled prompts when graph present; else on-disk prompt JSON
    payloads: dict[str, dict] = {}
    try:
        from pipeline.graph.store import GraphStore
        from pipeline.graph.prompt_assembler import assemble_location_prompt

        graph = GraphStore(project_dir).load()
        for lid in locs:
            payloads[lid] = assemble_location_prompt(graph, lid)
    except Exception as exc:
        print(f"[ab] graph assemble failed ({exc}); using prompt JSON", flush=True)
        for lid in locs:
            p = project_dir / "locations" / "prompts" / f"{lid}_location.json"
            payloads[lid] = json.loads(p.read_text(encoding="utf-8"))

    report = {
        "project": args.project,
        "stamp": stamp,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "locations": locs,
        "variants": [],
        "results": [],
    }
    print(f"[ab] out={out_root}", flush=True)

    for lid in locs:
        payload = payloads[lid]
        print(f"[ab] location {lid} full_base_chars={len(payload.get('prompt') or '')}", flush=True)
        for vid, density, previs, slim_base in VARIANTS:
            print(f"  -> {vid} density={density} previs={previs}", flush=True)
            try:
                meta = await _gen_one(
                    project_dir=project_dir,
                    location_id=lid,
                    variant_id=vid,
                    density=density,
                    previs=previs,
                    use_slim_base=slim_base,
                    full_payload=payload,
                    token=token,
                    xai=xai,
                    out_root=out_root,
                )
            except Exception as exc:  # noqa: BLE001
                meta = {
                    "variant": vid,
                    "location_id": lid,
                    "success": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            report["results"].append(meta)
            print(
                f"     success={meta.get('success')} base={meta.get('base_chars')} "
                f"prompt={meta.get('preview_grid_prompt_chars')} rough={meta.get('had_rough')} "
                f"err={meta.get('error')}",
                flush=True,
            )

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["ok"] = sum(1 for r in report["results"] if r.get("success"))
    rep_path = out_root / "ab_report.json"
    rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Markdown summary
    lines = [
        f"# Location prompt A/B — {stamp}",
        "",
        f"Project: `{args.project}`",
        f"OK: {report['ok']}/{len(report['results'])}",
        "",
        "| Location | Variant | base_chars | grid_prompt_chars | previs | success |",
        "|----------|---------|------------|-------------------|--------|---------|",
    ]
    for r in report["results"]:
        lines.append(
            f"| {r.get('location_id')} | {r.get('variant')} | {r.get('base_chars','')} | "
            f"{r.get('preview_grid_prompt_chars','')} | {r.get('had_rough')} | {r.get('success')} |"
        )
    lines += [
        "",
        "## Hypotheses",
        "1. **B skeleton_first** should best match rough massing (text starved).",
        "2. **A full+previs** domain-ok but layout drifts (text invents furniture).",
        "3. **E full no previs** worst spatial consistency.",
        "4. **D slim no previs** may stay domain-ok but free-associate layout.",
        "",
        f"Artifacts: `{out_root}`",
    ]
    md = out_root / "README.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    central = Path(
        os.environ.get("CENTRAL_DOCS_DIR")
        or r"C:\Users\Nikoles\Dropbox\01-Central-Docs"
    ) / "morpheuse-wire" / "logs"
    central.mkdir(parents=True, exist_ok=True)
    shutil.copy2(md, central / f"{stamp}_LOCATION_PROMPT_AB.md")
    print(f"[ab] wrote {rep_path}", flush=True)
    return 0 if report["ok"] >= len(locs) * 3 else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--project",
        default="interknotted_ep1_tune_spectrum_20260710-161129",
    )
    ap.add_argument(
        "--locations",
        default="loc_observatory_control_room,loc_tailor_shop_work_area",
    )
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
