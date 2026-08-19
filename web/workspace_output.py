"""Stage 6 output read model: available deliverables per active scope.

Lists what the Output tab can offer for download right now, grouped by the
northstar's three output forms — video (final assemblies + clips zip),
images (frame images zip), comic (pages zip + PDF). Every item an active
scope can produce is always listed; ``available``/``url`` reflect on-disk
truth so the tab can render pending deliverables without inventing
availability. Story Atom projects read scopes from onboarding and media from
Morpheus production state; pre-migration projects retain the graph-v5 reader.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import (
    active_project_scopes,
    project_scopes_from_config,
    read_onboarding_config,
)
from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_graph_v5 import is_direct_graph, load_graph_v5
from pipeline.storyatom.production_state import load_production_state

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


def _entity_reference_count(graph: dict[str, Any]) -> int:
    """Rendered reference images across the bible, deduplicated by path.

    Mirrors `export_archives.entity_reference_entries`: the media hangs off
    states, cast ages and location camera views, never off the entity node.
    """
    seen: set[str] = set()

    def take(values: Any) -> None:
        for value in values or []:
            text = str(value or "").strip()
            if text:
                seen.add(text)

    def states_of(item: Any) -> list[dict[str, Any]]:
        return [state for state in (item.get("states") or []) if isinstance(state, dict)]

    for member in graph.get("cast") or []:
        if isinstance(member, dict):
            for state in states_of(member):
                take(state.get("reference_artifact_ids"))
    for age in graph.get("ages") or []:
        if isinstance(age, dict):
            take(age.get("reference_artifact_ids"))
            for state in states_of(age):
                take(state.get("reference_artifact_ids"))
    for location in [*(graph.get("locations") or []), *(graph.get("sublocations") or [])]:
        if isinstance(location, dict):
            for state in states_of(location):
                take(state.get("reference_artifact_ids"))
            for view in location.get("camera_views") or []:
                if isinstance(view, dict):
                    take([view.get("asset_path")])
    for prop in graph.get("props") or []:
        if isinstance(prop, dict):
            for state in states_of(prop):
                take(state.get("reference_artifact_ids"))
    return len(seen)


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


def build_workspace_output(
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
    # A v5 graph is loaded only for a genuinely pre-Story-Atom project.
    graph = {} if story_atom_ready else load_graph_v5(project_dir)
    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    production = load_production_state(project_dir) if story_atom_ready else {}
    if story_atom_ready:
        scopes = project_scopes_from_config(config)
    elif is_direct_graph(graph):
        scopes = list(active_project_scopes(config, str(project.get("scope") or "")))
    else:
        # Legacy manifest projects predate the graph scalar; the onboarding
        # list (defaulting to film) is the only scope authority they have.
        scopes = project_scopes_from_config(config)

    if story_atom_ready:
        exports = {
            str(cid): row
            for cid, row in (production.get("artifacts") or {}).items()
            if isinstance(row, dict) and str(cid).startswith("export_")
        }
    else:
        exports = {
            str(item.get("export_id") or ""): item
            for item in graph.get("exports") or []
            if isinstance(item, dict)
        }
    reports = snapshot.get("reports") or {}
    outputs: list[dict[str, Any]] = []

    video_scopes = [scope for scope in scopes if scope in _VIDEO_EXPORT_SCOPES]
    for scope in video_scopes:
        node = exports.get(f"export_{scope}") or {}
        partial = bool(node.get("partial")) and node.get("status") == "degraded"
        ordered_clip_count = len(node.get("ordered_clip_ids") or [])
        omitted_clip_count = len(node.get("omitted_clip_ids") or [])
        rel = str(
            node.get("artifact_id")
            or node.get("video_artifact_id")
            or ""
        ) if node.get("status") in {"complete", "degraded"} else ""
        # A complete export or explicitly degraded partial preview is durable
        # evidence. The web pod signs the indexed Storage object directly.
        url = _project_file_url(project_dir, rel) if rel else None
        if url is None and scope == video_scopes[0]:
            # Legacy lane: phase-7 writes video/export/*_final.mp4 with no
            # graph export ledger; the snapshot already resolved it.
            url = reports.get("finalExport")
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
                }[scope] if not partial else "Preview cut",
                description=(
                    f"Partial preview — {ordered_clip_count} rendered clips assembled in "
                    f"authored order; {omitted_clip_count} authored clips remain omitted."
                    if partial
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
        clip_count = (
            _production_picture_count(
                production,
                authored_cids={f"video_{unit.cid}" for unit in story_atom.frames()},
                artifact_field="video_artifact_id",
            )
            if story_atom_ready
            else sum(
                1 for frame in snapshot.get("timelineFrames") or [] if frame.get("videoUrl")
            )
        )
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
            else sum(
                1
                for page in graph.get("pages") or []
                if isinstance(page, dict) and page.get("render_status") == "complete"
            )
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
    entity_count = (
        _production_entity_reference_count(production)
        if story_atom_ready
        else _entity_reference_count(graph)
    )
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
