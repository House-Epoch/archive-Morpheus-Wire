"""Force-rerender all location references: base + exterior + interior grids.

Spatial off (plan bypass). Clears existing location media first so the pass
is from scratch, then cloud-syncs location assets.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Repo root on path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROJECT = Path(
    os.environ.get(
        "MORPHEUSWIRE_FORCE_LOCATION_PROJECT",
        str(
            Path.home()
            / ".morpheuswire-local-data"
            / "projects"
            / "9835f239-5a5d-4797-a1b2-b3f8915e6e44"
            / "creation_test_1784505173541_01kxycr1h5cxas2ncpq67b8qzb"
        ),
    )
).resolve()


def _wipe_location_media(project_dir: Path) -> int:
    loc = project_dir / "locations"
    if not loc.is_dir():
        return 0
    removed = 0
    for path in loc.rglob("*"):
        if not path.is_file():
            continue
        name = path.name.lower()
        # Keep guide template if present; regenerate is cheap but leave it.
        if name == "grid_guide.png":
            continue
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def main() -> int:
    # Plan default: spatial optional off.
    os.environ["MORPHEUSWIRE_PREFERRED_SPATIAL"] = "0"
    os.environ["MORPHEUSWIRE_LOCATION_PREVIS"] = "off"
    os.environ.setdefault("MORPHEUSWIRE_LOCATION_GRID_MODE", "shot_spectrum_3x3")
    os.environ.setdefault("PYTHONUTF8", "1")

    print("project", PROJECT, PROJECT.is_dir())
    if not PROJECT.is_dir():
        print("FAIL missing project")
        return 2

    from pipeline.spatial.preferred_path import preferred_spatial_enabled
    from pipeline.handlers.location_grid import location_previs_enabled, location_grid_mode

    print("preferred_spatial", preferred_spatial_enabled())
    print("location_previs", location_previs_enabled())
    print("grid_mode", location_grid_mode())

    wiped = _wipe_location_media(PROJECT)
    print("wiped_location_files", wiped)

    from pipeline.handlers.location_grid import ensure_location_grid_guide

    guide = ensure_location_grid_guide(PROJECT)
    print("guide", guide, guide.stat().st_size if guide.is_file() else 0)

    from pipeline.ensemble.runner import EnsemblePipeline
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

    pipeline = EnsemblePipeline(PROJECT)
    pipeline.load_existing()
    runtime = EnsembleMediaRuntime(pipeline)
    graph = runtime._graph()
    print("locations", len(graph.locations))

    # Clear camera_view asset stamps so force truly regenerates attachments.
    for location in graph.locations:
        for view in location.camera_views:
            view.asset_path = ""
            view.untagged_asset_path = ""
        location.spatial.grid_artifact_ids = []

    from pipeline.ensemble.media_runtime import MediaRenderReport

    report = MediaRenderReport(operation="force_location_dual")
    asyncio.run(
        runtime._render_location_references(  # noqa: SLF001 - operator force path
            report,
            progress=None,
            only=None,
            force=True,
        )
    )
    pipeline._save_graph()
    print("RENDERED", len(report.rendered))
    for item in report.rendered:
        print(" ", item)
    print("SKIPPED", len(report.skipped))
    print("FAILURES", report.failures)
    print("graph saved")

    # Spot-check dual sheets
    loc_ids = [loc.location_id for loc in graph.locations]
    if loc_ids:
        sample = loc_ids[0]
        for kind in ("exterior", "interior"):
            p = PROJECT / f"locations/{sample}_{kind}_grid.png"
            print(f"sample {kind}", p.is_file(), p if p.is_file() else "")
        legacy = PROJECT / f"locations/{sample}_grid.png"
        print("sample legacy alias", legacy.is_file())
        variants = list((PROJECT / "locations" / "variants").glob(f"{sample}_*.png"))
        print("sample variants", len(variants))

    # Cloud sync location tree
    try:
        from persistence.runtime import get_persistence_client

        persistence = get_persistence_client()
        if persistence is None:
            print("sync skipped: no persistence client")
        else:

            async def _sync_locations() -> tuple[int, int]:
                o = f = 0
                for path in sorted((PROJECT / "locations").rglob("*")):
                    if not path.is_file():
                        continue
                    rel = path.relative_to(PROJECT).as_posix()
                    try:
                        await persistence.ensure_asset_synced(PROJECT, rel)
                        print("SYNC", rel)
                        o += 1
                    except Exception as exc:  # noqa: BLE001
                        print("SYNC_FAIL", rel, type(exc).__name__, exc)
                        f += 1
                return o, f

            ok, fail = asyncio.run(_sync_locations())
            print(f"sync ok={ok} fail={fail}")
    except Exception as exc:  # noqa: BLE001
        print("sync skipped", type(exc).__name__, exc)

    print("DONE")
    return 0 if not report.failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
