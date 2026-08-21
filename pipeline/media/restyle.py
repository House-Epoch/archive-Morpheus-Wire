"""Restyle native production images without consulting an authored mirror."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from core.media_item_billing import (
    MediaItemBillingError,
    MediaItemLease,
    media_item_rate,
    reserve_media_item,
)
from pipeline.ensemble.spend import MediaSpendPlan, finalize_spend_plan
from pipeline.handlers.models import RestyleImageInput
from pipeline.media_style import resolve_media_style_prefix
from pipeline.media.workflow import (
    AuthoringRevisionMismatchError,
    MediaWorkflowError,
    SpendGrant,
    WorkflowReport,
    _content_hash,
    _require_expected_authoring_revision,
    _require_plan_authorization,
)
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph


def _restyle_inventory(
    sa: StoryAtomGraph,
    only: Sequence[str] | None,
    *,
    authoring_hash: str,
    target_media_style: str,
    target_media_style_prefix: str,
) -> tuple[dict[str, list[tuple[str, dict[str, Any]]]], tuple[str, ...]]:
    wanted = {str(item).strip() for item in (only or []) if str(item).strip()}
    by_path: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for cid, row in (sa.production.get("artifacts") or {}).items():
        if not isinstance(row, dict):
            continue
        rel = str(row.get("image_artifact_id") or "").strip()
        if rel:
            by_path.setdefault(rel, []).append((str(cid), row))
    if wanted:
        by_path = {
            rel: records
            for rel, records in by_path.items()
            if any(cid in wanted for cid, _row in records)
        }

    def _record_is_current(row: dict[str, Any]) -> bool:
        return (
            str(row.get("status") or "").strip().lower()
            in {"complete", "success", "succeeded"}
            and str(row.get("media_style") or "").strip() == target_media_style
            and str(row.get("media_style_prefix") or "").strip()
            == target_media_style_prefix
            and str(row.get("restyle_input_hash") or "").strip()
            == authoring_hash
        )

    payable = tuple(
        rel
        for rel, records in sorted(by_path.items())
        if (sa.project_dir / rel).is_file()
        and not all(_record_is_current(row) for _cid, row in records)
    )
    return by_path, payable


def _restyle_target(
    sa: StoryAtomGraph,
    target_media_style: str | None,
) -> tuple[str, str, str]:
    target_style = str(target_media_style or sa.media_style or "").strip()
    target_prefix = (
        resolve_media_style_prefix(None, target_style)
        if target_media_style is not None
        else sa.media_style_prefix
    )
    original_style = sa.media_style
    original_prefix = sa.media_style_prefix
    try:
        sa.media_style = target_style
        sa.media_style_prefix = target_prefix
        authoring_hash = sa.authoring_hash("restyle")
    finally:
        sa.media_style = original_style
        sa.media_style_prefix = original_prefix
    return target_style, target_prefix, authoring_hash


def _finalize_restyle_spend_plan(
    sa: StoryAtomGraph,
    payable_paths: Sequence[str],
    *,
    authoring_revision: str,
    authoring_hash: str,
) -> MediaSpendPlan:
    return finalize_spend_plan(
        project_id=sa.project_dir.name,
        stage="restyle",
        authoring_hash=authoring_hash,
        authoring_revision=authoring_revision,
        items=tuple(f"restyle:{rel}" for rel in payable_paths),
    )


def build_restyle_spend_plan(
    project_dir: Path | str,
    *,
    only: Sequence[str] | None = None,
    expected_authoring_revision: str | None = None,
    target_media_style: str | None = None,
) -> MediaSpendPlan:
    """Seal the exact revision/path plan used by the native restyle executor.

    The style-change endpoint uses this before queueing ``media_restyle`` so its
    gate voucher, database authorization, and credit hold cover byte-for-byte
    the same unit set the worker will enforce.
    """
    authoring_revision = _require_expected_authoring_revision(
        project_dir, expected_authoring_revision
    )
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to restyle at {project_dir}")
    target_style, target_prefix, authoring_hash = _restyle_target(
        sa, target_media_style
    )
    _by_path, payable_paths = _restyle_inventory(
        sa,
        only,
        authoring_hash=authoring_hash,
        target_media_style=target_style,
        target_media_style_prefix=target_prefix,
    )
    _require_expected_authoring_revision(
        sa.project_dir, expected_authoring_revision
    )
    return _finalize_restyle_spend_plan(
        sa,
        payable_paths,
        authoring_revision=authoring_revision,
        authoring_hash=authoring_hash,
    )


async def run_media_restyle(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
    expected_authoring_revision: str | None = None,
) -> WorkflowReport:
    authoring_revision = _require_expected_authoring_revision(
        project_dir, expected_authoring_revision
    )
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to restyle at {project_dir}")
    target_style, target_prefix, authoring_hash = _restyle_target(sa, None)
    by_path, payable_paths = _restyle_inventory(
        sa,
        only,
        authoring_hash=authoring_hash,
        target_media_style=target_style,
        target_media_style_prefix=target_prefix,
    )

    report = WorkflowReport(kind="media_restyle", stage="restyle")
    report.planned = list(payable_paths)
    if not by_path:
        report.notes.append("no production images are recorded for restyling")
        return report

    for rel in sorted(by_path):
        if rel in payable_paths:
            continue
        if (sa.project_dir / rel).is_file():
            report.skipped.append(rel)
        else:
            report.fail(rel, "source image is not hydrated")
    if not payable_paths:
        report.notes.append("every hydrated production image already matches the target style")
        return report

    # Do not authorize a unit inventory assembled across an authoring
    # revision transition.
    _require_expected_authoring_revision(
        sa.project_dir, expected_authoring_revision
    )
    plan = _finalize_restyle_spend_plan(
        sa,
        payable_paths,
        authoring_revision=authoring_revision,
        authoring_hash=authoring_hash,
    )
    plan = _require_plan_authorization(
        sa.project_dir,
        plan,
        require_spend=require_spend,
        grant=grant,
    )
    report.plan_hash = plan.plan_hash
    report.estimated_max_usd = plan.estimated_max_usd

    pictures = {picture.cid: picture for picture in sa.pictures()}
    page_ids = {
        str(page.get("cid") or "").strip()
        for page in sa.pages()
        if str(page.get("cid") or "").strip()
    }

    async with handler:
        for rel in payable_paths:
            records = by_path[rel]
            source = sa.project_dir / rel
            staged = source.with_name(f"{source.stem}.restyled{source.suffix}")
            lease = MediaItemLease(enabled=False, item_id=rel, stage="restyle")
            provider_completed = False
            _require_expected_authoring_revision(
                sa.project_dir, expected_authoring_revision
            )
            try:
                rate = media_item_rate("restyle")
                lease = await reserve_media_item(
                    project_dir=sa.project_dir,
                    stage="restyle",
                    item_id=f"restyle:{rel}",
                    input_hash=f"{plan.authoring_hash}:{rel}",
                    provider=rate.provider,
                    model=rate.model,
                    max_cost_usd=rate.max_cost_usd,
                    durable_artifact_path=rel,
                    metadata={
                        "artifact_path": rel,
                        "artifact_ids": [cid for cid, _row in records],
                    },
                )
                if lease.should_execute:
                    with lease.usage_context():
                        output = await handler.generate(
                            RestyleImageInput(
                                source_path=source,
                                output_path=staged,
                                media_style_prefix=sa.media_style_prefix,
                                media_style=sa.media_style,
                                asset_kind=str(
                                    records[0][1].get("kind") or "image"
                                ),
                                asset_id=records[0][0],
                            )
                        )
                    produced = (
                        Path(output.image_path)
                        if getattr(output, "image_path", None)
                        else None
                    )
                    if produced is None or not produced.is_file():
                        raise MediaWorkflowError(
                            getattr(
                                output,
                                "error",
                                "restyle provider returned no image",
                            )
                        )
                    _require_expected_authoring_revision(
                        sa.project_dir, expected_authoring_revision
                    )
                    produced.replace(source)
                    provider_completed = True
                elif not source.is_file():
                    raise MediaWorkflowError(
                        f"{rel} settled restyle is unavailable after hydration"
                    )
                else:
                    provider_completed = True
                report.rendered.append(rel)
                for cid, row in records:
                    row["status"] = "complete"
                    row["media_style"] = sa.media_style
                    row["media_style_prefix"] = sa.media_style_prefix
                    row["restyle_input_hash"] = plan.authoring_hash
                    if cid in pictures:
                        row["input_hash"] = sa.unit_input_hash(pictures[cid])
                    elif cid in page_ids:
                        row["input_hash"] = sa.page_input_hash(cid)
                    else:
                        # Reference hashes are owned by their native reference
                        # task. Absence is safer than retaining a provably old
                        # hash that would silently authorize another paid draw.
                        row.pop("input_hash", None)
                sa.save_production()
                await lease.settle(
                    artifact_content_hash=(
                        lease.reconciled_artifact_hash or _content_hash(source)
                    ),
                )
            except MediaItemBillingError:
                staged.unlink(missing_ok=True)
                raise
            except AuthoringRevisionMismatchError:
                if lease.enabled and not provider_completed:
                    await lease.release("authoring_revision_mismatch")
                staged.unlink(missing_ok=True)
                raise
            except Exception as exc:  # noqa: BLE001 - preserve original on failure
                if lease.enabled and not provider_completed:
                    try:
                        await lease.release(f"{type(exc).__name__}: {exc}")
                    except Exception:
                        pass
                staged.unlink(missing_ok=True)
                report.fail(rel, f"{type(exc).__name__}: {exc}")

    # Existing clips depict the old still/style. Keep their artifact pointer
    # for branch restore, but make the production status explicit so the next
    # native clip operation re-renders them.
    for cid, row in (sa.production.get("artifacts") or {}).items():
        if isinstance(row, dict) and (str(cid).startswith("video_") or row.get("video_artifact_id")):
            row["status"] = "stale"
    sa.save_production()
    return report


__all__ = ["build_restyle_spend_plan", "run_media_restyle"]
