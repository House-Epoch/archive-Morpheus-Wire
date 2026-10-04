"""Command-line entry point for Story-Atom-native Morpheus media operations."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv


APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(APP_DIR / ".env")
    load_dotenv(APP_DIR / ".env.local", override=True)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Morpheus media handlers from the authoritative Story Atom graph"
    )
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument(
        "--render",
        required=True,
        choices=("references", "frames", "clips", "pages", "export", "restyle", "swap"),
    )
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--new-reference",
        default="",
        help="swap only: project-relative path of the plate to swap in (else the entity's current plate)",
    )
    parser.add_argument(
        "--frame",
        action="append",
        default=[],
        help="swap only: narrow the edit to these frame ids (else every rendered frame showing the entity)",
    )
    parser.add_argument(
        "--expected-authoring-revision",
        default="",
        help=(
            "Refuse package-native media work unless the current Story Atom "
            "authoring revision exactly matches this value"
        ),
    )
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> dict[str, object]:
    # Web/worker project hydration deliberately keeps large media in Storage.
    # A provider operation needs its exact visual inputs locally, so hydrate
    # only those asset kinds here instead of depending on a retired runtime's
    # broad project download side effect.
    input_kinds = {
        "references": ["cast_asset", "location_asset", "prop_asset"],
        "frames": ["cast_asset", "location_asset", "prop_asset"],
        "pages": ["cast_asset", "location_asset", "prop_asset"],
        "clips": ["cast_asset", "location_asset", "prop_asset", "frame_image"],
        "restyle": ["cast_asset", "location_asset", "prop_asset", "frame_image", "comic_page"],
        "swap": ["cast_asset", "prop_asset", "frame_image"],
    }.get(args.render)
    if input_kinds:
        try:
            from persistence import get_assets_persistence

            persistence = get_assets_persistence()
            if persistence is not None:
                await persistence.hydrate_project_tree(
                    args.project_dir.name,
                    args.project_dir.parent,
                    scaffold_only=False,
                    asset_kinds=input_kinds,
                )
        except Exception as exc:  # noqa: BLE001 - workflow reports named missing inputs
            print(f"[media] targeted input hydration failed: {type(exc).__name__}: {exc}", flush=True)

    if args.render == "export":
        from pipeline.media.export import run_native_export
        from pipeline.storyatom.live_terminal_bind import verify_native_export_terminal

        expected_revision = str(args.expected_authoring_revision or "").strip() or None
        report = await run_native_export(
            args.project_dir,
            expected_authoring_revision=expected_revision,
            only_clip_ids=args.only or None,
        )
        if not report.failed:
            try:
                await verify_native_export_terminal(
                    args.project_dir, report,
                    expected_authoring_revision=expected_revision,
                )
            except Exception as exc:  # noqa: BLE001 - terminal output is fail-closed
                report.fail("export:terminal_bind", "terminal_bind_missing_artifacts: "
                            + f"{type(exc).__name__}: {exc}")
        return report.to_dict()

    # The paid clip executor must never be the thing that discovers Video v2 is
    # unauthored. Production normally reaches here after the worker's dedicated
    # Story Atom stage-5 child, but direct/local CLI calls historically skipped
    # that child, checked packages too early, then fell through to Morpheus's
    # legacy semantic clip packer. Make the boundary idempotent here as well:
    # finished video agents (current v2 clip packages) are an immediate no-op
    # so clip production can run; otherwise run the 9 -> 10 -> 11 directing
    # bundle and package once before any clip plan read.
    if args.render == "clips" and not args.expected_authoring_revision:
        from pipeline.storyatom.adapter import run_stage_video

        authored = await asyncio.to_thread(run_stage_video, args.project_dir)
        if not authored.ok:
            raise RuntimeError(
                "Story Atom Video v2 authoring failed before paid clip execution: "
                + (authored.stderr_tail or authored.stdout_tail or "unknown error")
            )

    from pipeline.handlers import get_handler
    from pipeline.media.workflow import run_clip_generation, run_image_generation, run_page_generation

    handler_name = {
        "references": "cast_image",
        "clips": "video_clip",
        "restyle": "restyle_image",
        "swap": "image_edit",
    }.get(args.render, "frame")
    handler = get_handler(
        handler_name,
        replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
        xai_key=str(os.getenv("XAI_API_KEY") or ""),
    )
    if args.render == "swap":
        # One entity per run: ``--only`` names who is being swapped, the
        # approved request file (or the flags) says with what and where.
        from pipeline.media.entity_swap import run_entity_swap_lane

        targets = [str(item).strip() for item in args.only if str(item).strip()]
        if len(targets) != 1:
            raise RuntimeError("--render swap takes exactly one --only <entity_id>")
        report = await run_entity_swap_lane(
            args.project_dir,
            entity_id=targets[0],
            new_reference_rel=str(args.new_reference or "").strip() or None,
            frame_ids=[str(item).strip() for item in args.frame if str(item).strip()] or None,
            handler=handler,
            expected_authoring_revision=(
                str(args.expected_authoring_revision or "").strip() or None
            ),
        )
        return report.to_dict()
    if args.render == "references":
        from pipeline.media.reference_workflow import run_reference_generation
        operation = run_reference_generation
    elif args.render == "restyle":
        from pipeline.media.restyle import run_media_restyle
        report = await run_media_restyle(
            args.project_dir,
            handler=handler,
            only=args.only or None,
            expected_authoring_revision=(
                str(args.expected_authoring_revision or "").strip() or None
            ),
        )
        return report.to_dict()
    else:
        operation = {
            "frames": run_image_generation,
            "clips": run_clip_generation,
            "pages": run_page_generation,
        }[args.render]
    operation_kwargs: dict[str, object] = {
        "handler": handler,
        "only": args.only or None,
        "force": bool(args.force),
    }
    if args.render in {"references", "frames", "clips", "pages"}:
        operation_kwargs["expected_authoring_revision"] = (
            str(args.expected_authoring_revision or "").strip() or None
        )
    report = await operation(args.project_dir, **operation_kwargs)
    return report.to_dict()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = asyncio.run(_run(args))
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        leftover = report.get("leftover") if isinstance(report.get("leftover"), list) else []
        failed = report.get("failed") if isinstance(report.get("failed"), list) else []
        leftover_ids = {
            str(item).strip() for item in leftover if str(item).strip()
        }
        genuine_failed = [
            item
            for item in failed
            if not (
                isinstance(item, dict)
                and str(item.get("id") or "").strip() in leftover_ids
            )
        ]
        return 0 if not genuine_failed else 1
    finally:
        try:
            from core.usage_tracking import flush_usage_tracker_sync
            flushed = flush_usage_tracker_sync()
            if flushed:
                print(f"[usage] flushed {flushed} pending cost row(s)", flush=True)
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
