"""Stage 6 output read model: available deliverables per active scope.

Lists what the Output tab can offer for download right now, grouped by the
northstar's three output forms — video (final film + clips zip),
images (frame images zip), comic (pages zip + PDF). Every item an active
scope can produce is always listed. Final film and clips ZIP are assembled
on request; they are not stored project assets. Story Atom projects read
scopes from onboarding and media from Morpheus production state.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import (
    project_scopes_from_config,
    read_onboarding_config,
)
from pipeline.storyatom.production_state import load_production_state
from web.workspace_assets import project_file_url as _project_file_url

# ExportNode scopes with a final video assembly (music_video renders clips
# but has no export variant in the beta).
_VIDEO_EXPORT_SCOPES = ("film", "short_story", "trailer")


def comic_export_rels(project_dir: Path) -> dict[str, str | None]:
    """Project-relative paths of the comic deliverables, when present.

    Matches the ``comic/export/project_<safe>_comic_pages.zip`` /
    ``..._comic.pdf`` naming written by ``EnsembleMediaRuntime._export_comic``
    without re-deriving the sanitized project token.
    """
    export_dir = project_dir / "comic" / "export"

    def first(pattern: str) -> str | None:
        matches = sorted(export_dir.glob(pattern)) if export_dir.is_dir() else []
        return matches[0].relative_to(project_dir).as_posix() if matches else None

    return {"pagesZip": first("*_comic_pages.zip"), "pdf": first("*_comic.pdf")}


def wiki_pdf_rel(project_dir: Path) -> str | None:
    """The Story Atom wiki harvested into ``reports/``, when one was produced.

    `storyatom.adapter.package_wiki` copies it to ``reports/<slug>_wiki.pdf``;
    the slug comes from the project name, so it is matched by shape rather than
    re-derived.
    """
    reports = project_dir / "reports"
    matches = sorted(reports.glob("*_wiki.pdf")) if reports.is_dir() else []
    return matches[0].relative_to(project_dir).as_posix() if matches else None


def _production_entity_reference_count(production: dict[str, Any]) -> int:
    seen: set[str] = set()
    for row in (production.get("artifacts") or {}).values():
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "").lower()
        if not any(token in kind for token in ("cast", "location", "prop")):
            continue
        rel = str(row.get("image_artifact_id") or "").strip()
        if rel:
            seen.add(rel)
    return len(seen)


def _production_picture_count(
    production: dict[str, Any],
    *,
    authored_cids: set[str],
    artifact_field: str,
) -> int:
    """Count durable media only at canonical authored Story Atom identities."""
    return sum(
        1
        for cid, row in (production.get("artifacts") or {}).items()
        if str(cid) in authored_cids
        and isinstance(row, dict)
        and bool(str(row.get(artifact_field) or "").strip())
    )


def _output_item(
    *,
    item_id: str,
    form: str,
    scope: str | None,
    kind: str,
    label: str,
    description: str,
    url: str | None,
    count: int | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "form": form,
        "scope": scope,
        "kind": kind,
        "label": label,
        "description": description,
        "available": bool(url),
        "url": url,
        "count": count,
        "error": error or None,
    }


def build_production_workspace_output(project_id: str, project_dir: Path, projection: dict) -> dict[str, Any]:
    """The active director run is the only media output authority."""
    scopes = project_scopes_from_config(read_onboarding_config(project_dir))
    rows = []
    for item_id, form, kind, label, stage, endpoint in (
            ('images-zip', 'images', 'archive', 'Frame images + prompts ZIP', 'frames', 'storyboard/images.zip'),
            ('storyboard-pdf', 'images', 'document', 'Storyboard PDF', 'frames', 'storyboard/storyboard.pdf'),
            ('film-final', 'video', 'video', 'Final film', 'clips', 'video/export.mp4'),
            ('clips-zip', 'video', 'archive', 'Video clips ZIP', 'clips', 'video/clips.zip')):
        complete = projection[stage + '_complete'] and not projection['stale']
        missing = projection[stage + '_missing']
        message = ('Every generated ' + stage[:-1] + ' in the authored run order.' if complete else
            'Waiting for current generated ' + stage + (': ' + ', '.join(missing) if missing else ' and authored lane preparation.'))
        rows.append(_output_item(item_id=item_id, form=form, scope='film' if stage == 'clips' else None,
            kind=kind, label=label, description=message,
            url=f'/api/projects/{project_id}/{endpoint}' if complete else None, count=len(projection[stage])))
    return {'projectId': project_id, 'scopes': scopes, 'outputs': rows,
        'productionRunId': projection['run_id'], 'revision': projection['revision_stamp']}


def build_workspace_output(
    project_id: str,
    project_dir: Path,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        return _build_workspace_output(project_id, project_dir, snapshot)


def _build_workspace_output(
    project_id: str,
    project_dir: Path,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    config = read_onboarding_config(project_dir)
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        story_atom_ready = story_atom.ready
    except Exception:  # noqa: BLE001 - output falls back for legacy projects
        story_atom = None
        story_atom_ready = False
    production = load_production_state(project_dir) if story_atom_ready else {}
    # Story Atom is the only story model, so onboarding is the scope authority.
    scopes = project_scopes_from_config(config)

    exports = {
        str(cid): row
        for cid, row in (production.get("artifacts") or {}).items()
        if isinstance(row, dict) and str(cid).startswith("export_")
    }
    outputs: list[dict[str, Any]] = []

    video_scopes = [scope for scope in scopes if scope in _VIDEO_EXPORT_SCOPES]
    clip_count = (
        0
        if story_atom_ready and video_scopes
        else sum(
            1 for frame in snapshot.get("timelineFrames") or [] if frame.get("videoUrl")
        )
        if video_scopes
        else 0
    )
    for scope in video_scopes:
        node = exports.get(f"export_{scope}") or {}
        plan_error = "Story Atom clip authority is unavailable."
        complete = False
        if story_atom_ready:
            from pipeline.media.export import _plan_video_export

            plan = _plan_video_export(story_atom, scope)
            plan_error = plan.error
            complete = not plan.error and bool(plan.rels) and not plan.partial
            # V2 clips may consume several frame aliases. Count the logical
            # package units the export uses, including missing/blocked siblings.
            clip_count = max(clip_count, len(plan.logical_ids))
        # This URL always means the full authored film. A previous preview
        # stamp cannot authorize a silently shortened final download.
        url = (
            f"/api/projects/{project_id}/video/export.mp4?scope={scope}"
            if complete
            else None
        )
        outputs.append(
            _output_item(
                item_id=f"{scope}-final",
                form="video",
                scope=scope,
                kind="video",
                label={
                    "film": "Final film",
                    "short_story": "Short story film",
                    "trailer": "Trailer cut",
                }[scope],
                description=(
                    f"Waiting for the complete authored sequence: {plan_error}"
                    if plan_error
                    else {
                        "film": "Full assembled program — every approved clip stitched in timeline order.",
                        "short_story": "Concise short-film assembly from the approved story timeline.",
                        "trailer": "Trailer assembly from the authored trailer cut.",
                    }[scope]
                ),
                url=url,
                error=str(node.get("error") or "") if node.get("status") == "failed" else None,
            )
        )
    if video_scopes:
        outputs.append(
            _output_item(
                item_id="clips-zip",
                form="video",
                scope=video_scopes[0],
                kind="archive",
                label="Video clips ZIP",
                description="Every rendered timeline clip as separate files, plus a clip_index.json manifest.",
                url=f"/api/projects/{project_id}/video/clips.zip" if clip_count else None,
                count=clip_count,
            )
        )

    # Both image deliverables read frame images, and a comic renders none: its
    # `pages` phase replaced beats and frames, so the panels stay prose the page
    # render consumes (FRAME_RENDER_SCOPES, and the Frames tab a comic is not
    # offered either). Listing them anyway put two rows on a comic's Output tab
    # that were pending on 11 drawn pages and could never become anything else.
    from pipeline.ensemble.media_plan import FRAME_RENDER_SCOPES

    if FRAME_RENDER_SCOPES & set(scopes):
        image_count = (
            _production_picture_count(
                production,
                authored_cids={unit.cid for unit in story_atom.frames()},
                artifact_field="image_artifact_id",
            )
            if story_atom_ready
            else sum(
                1
                for frame in snapshot.get("storyboardFrames") or []
                if frame.get("imageUrl") or frame.get("thumbnailUrl")
            )
        )
        outputs.append(
            _output_item(
                item_id="images-zip",
                form="images",
                scope=None,
                kind="archive",
                label="Frame images + prompts ZIP",
                description=(
                    "All approved frame images in story order, each paired with a .txt of its "
                    "prompt, plus a frame_index.json manifest."
                ),
                url=f"/api/projects/{project_id}/storyboard/images.zip" if image_count else None,
                count=image_count,
            )
        )
        outputs.append(
            _output_item(
                item_id="storyboard-pdf",
                form="images",
                scope=None,
                kind="document",
                label="Storyboard PDF",
                description="Paged storyboard — six captioned frames per sheet, in story order.",
                url=(
                    f"/api/projects/{project_id}/storyboard/storyboard.pdf" if image_count else None
                ),
                count=image_count,
            )
        )

    if "comic" in scopes:
        rels = comic_export_rels(project_dir)
        comic_node = exports.get("export_comic") or {}
        comic_error = (
            str(comic_node.get("error") or "") if comic_node.get("status") == "failed" else None
        )
        page_count = (
            _production_picture_count(
                production,
                authored_cids={str(page.get("cid") or "") for page in story_atom.pages()},
                artifact_field="image_artifact_id",
            )
            if story_atom_ready
            else 0
        )
        pdf_rel = (
            str(comic_node.get("artifact_id") or "")
            if comic_node.get("status") == "complete"
            else ""
        ) or str(rels["pdf"] or "")
        archive_rel = (
            str(comic_node.get("archive_artifact_id") or "")
            if comic_node.get("status") == "complete"
            else ""
        ) or str(rels["pagesZip"] or "")
        outputs.append(
            _output_item(
                item_id="comic-pages-zip",
                form="comic",
                scope="comic",
                kind="archive",
                label="Comic pages ZIP",
                description="Every rendered comic page in reading order, plus a page_index.json manifest.",
                url=(
                    _project_file_url(project_dir, archive_rel)
                    if archive_rel
                    else f"/api/projects/{project_id}/comic/pages.zip" if page_count else None
                ),
                count=page_count,
                error=comic_error,
            )
        )
        outputs.append(
            _output_item(
                item_id="comic-pdf",
                form="comic",
                scope="comic",
                kind="document",
                label="Comic PDF",
                description="One sheet per rendered page, assembled for print or sharing.",
                url=_project_file_url(project_dir, pdf_rel),
                count=page_count,
                error=comic_error,
            )
        )

    # Reference deliverables: everything the project authored that is not the
    # scope's headline artifact. These are listed whenever they exist, for
    # every scope — a wiki, a script and a bible of rendered entity media are
    # the same things whether the project ships a film, an issue or a cut, and
    # gating them behind the render stage meant a project could sit on all
    # three for hours with an Output tab that said it had nothing.
    script_text = (
        story_atom.script_markdown()
        if story_atom_ready and story_atom is not None
        else str(snapshot.get("scriptText") or "").strip()
    )
    outputs.append(
        _output_item(
            item_id="script-md",
            form="reference",
            scope=None,
            kind="document",
            label="Script",
            description="The authored script in story order, as the Script tab renders it.",
            url=f"/api/projects/{project_id}/script.md" if script_text else None,
        )
    )
    wiki_rel = wiki_pdf_rel(project_dir)
    outputs.append(
        _output_item(
            item_id="wiki-pdf",
            form="reference",
            scope=None,
            kind="document",
            label="Project wiki",
            description="Story Atom's wiki for the project: world, cast, locations and continuity.",
            url=_project_file_url(project_dir, wiki_rel),
        )
    )
    entity_count = _production_entity_reference_count(production)
    outputs.append(
        _output_item(
            item_id="entities-zip",
            form="reference",
            scope=None,
            kind="archive",
            label="Bible media ZIP",
            description=(
                "Every rendered cast, location and prop reference — wardrobe and age "
                "variants included — foldered by kind, plus an entity_index.json manifest."
            ),
            url=f"/api/projects/{project_id}/bible/entities.zip" if entity_count else None,
            count=entity_count,
        )
    )

    return {"projectId": project_id, "scopes": scopes, "outputs": outputs}
