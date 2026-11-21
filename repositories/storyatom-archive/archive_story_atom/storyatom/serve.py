"""The web service: intake, the document map, the gates, the artifacts.

Deliberately small. v1.5's real surfaces are the CLI and the store, and the
service is a way to look at a sandbox from a browser rather than a second
implementation of the pipeline — so a run started here goes through
`cli.run_waves`, the same function `python -m storyatom run` calls. Two copies
of "what a run does" is how the queued path and the interactive path drift
apart, and the queued one is never the one anybody exercises.

The endpoints track the v1.5 artifacts and nothing else. `story_atom.json` is
gone because the package layer writes one graph file under one name; the
scene/beat/frame timeline is gone because the graph no longer has that shape —
the document map replaced it, and a map page is a file on disk rather than a
projection this module has to know how to walk.

Reading is all this offers over the store. Editing goes through `ask` and
`apply`, where a person approves a patch set by id, and putting a text box in
front of that would be putting a write path in front of the approval it exists
to require.
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from storyatom.cli import run_waves
from storyatom.config import Config, load_config
from storyatom.intake.multi import intake_files
from storyatom.policy import resolve_frame_budget
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxError, SandboxProject

log = logging.getLogger("storyatom.serve")

TABS = ("map", "gates", "waves", "wiki")


def waves_for(raw: str) -> list[str]:
    """Parse the wave list a form submitted. Recorded as asked, never reordered.

    `all` is every wave. Anything else is taken verbatim, including an order
    nobody would run on purpose — `run_waves` reports a name that is not a wave
    and the run stops there, which is a better answer than this quietly
    correcting it into one that is.
    """
    from storyatom.waves.spec import WAVE_ORDER

    values = [part.strip() for part in (raw or "all").split(",") if part.strip()]
    if not values or values == ["all"]:
        return list(WAVE_ORDER)
    return values


def gates_for(raw: str, cfg: Config) -> tuple[str, ...]:
    values = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if not values:
        return tuple(cfg.gate_waves)
    if len(values) == 1 and values[0].lower() in ("none", "off"):
        return ()
    return tuple(values)


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or load_config()
    app = FastAPI(title="Story Atom", version="1.5.0")
    templates_dir = cfg.workspace_root / "templates"
    static_dir = cfg.workspace_root / "static"
    static_dir.mkdir(exist_ok=True)
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    running: set[str] = set()

    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def _open(project_id: str) -> SandboxProject:
        try:
            return SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e

    def _file(project: SandboxProject, rel: str, *, media: str) -> FileResponse:
        path = project.resolve(rel)
        if not path.is_file():
            raise HTTPException(404, f"{rel} is not in this sandbox yet")
        return FileResponse(path, media_type=media, filename=path.name)

    # ---- pages ----------------------------------------------------------

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "storyatom"}

    @app.get("/", response_class=HTMLResponse)
    async def home() -> HTMLResponse:
        tpl = env.get_template("index.html")
        return HTMLResponse(
            tpl.render(
                projects=SandboxProject.list_projects(cfg.sandbox_root),
                gate_default=", ".join(cfg.gate_waves) or "none",
            )
        )

    @app.get("/projects/{project_id}", response_class=HTMLResponse)
    async def project_page(project_id: str, tab: str = "map") -> HTMLResponse:
        project = _open(project_id)
        status = project.read_json(P.STATUS) if project.exists(P.STATUS) else {}
        wiki_model = (
            project.read_json(P.WIKI_MODEL) if project.exists(P.WIKI_MODEL) else None
        )
        tpl = env.get_template("project.html")
        return HTMLResponse(
            tpl.render(
                project_id=project.project_id,
                status=status,
                tab=tab if tab in TABS else "map",
                map_index=_map_index(project),
                gates=_gates(project),
                wiki_model=wiki_model,
                has_graph=project.exists(P.PROJECT_GRAPH),
                has_wiki=project.exists(P.PROJECT_WIKI_PDF),
                running=project.project_id in running,
            )
        )

    # ---- the store's projections ---------------------------------------

    @app.get("/v1/projects")
    async def api_list_projects() -> JSONResponse:
        return JSONResponse({"projects": SandboxProject.list_projects(cfg.sandbox_root)})

    @app.get("/v1/projects/{project_id}")
    async def api_status(project_id: str) -> JSONResponse:
        project = _open(project_id)
        if not project.exists(P.STATUS):
            raise HTTPException(404, "status.json is not in this sandbox")
        return JSONResponse(project.read_json(P.STATUS))

    @app.get("/v1/projects/{project_id}/graph")
    async def api_graph(project_id: str) -> FileResponse:
        return _file(_open(project_id), P.PROJECT_GRAPH, media="application/json")

    @app.get("/v1/projects/{project_id}/map")
    async def api_map(project_id: str) -> JSONResponse:
        project = _open(project_id)
        return JSONResponse({"pages": _map_index(project)})

    @app.get("/v1/projects/{project_id}/map/{type}/{cid}", response_class=PlainTextResponse)
    async def api_map_page(project_id: str, type: str, cid: str) -> PlainTextResponse:
        """One document-map page, as markdown.

        Served as text rather than rendered: the page is the projection the SDK
        and the gates read, and an HTML version of it would be a second
        rendering to keep in step with the first.
        """
        project = _open(project_id)
        rel = P.map_page(type, cid)
        try:
            path = project.resolve(rel)
        except SandboxError as e:
            raise HTTPException(400, str(e)) from e
        if not path.is_file():
            raise HTTPException(404, f"{rel} has not been projected")
        return PlainTextResponse(
            path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8"
        )

    @app.get("/v1/projects/{project_id}/gates")
    async def api_gates(project_id: str) -> JSONResponse:
        return JSONResponse({"gates": _gates(_open(project_id))})

    @app.get("/v1/projects/{project_id}/gates/{wave}")
    async def api_gate(project_id: str, wave: str) -> JSONResponse:
        project = _open(project_id)
        rel = P.gate(wave)
        if not project.exists(rel):
            raise HTTPException(404, f"no gate was written at wave {wave}")
        return JSONResponse(project.read_json(rel))

    @app.get("/v1/projects/{project_id}/wiki.pdf")
    async def api_wiki(project_id: str) -> FileResponse:
        return _file(_open(project_id), P.PROJECT_WIKI_PDF, media="application/pdf")

    @app.get("/v1/projects/{project_id}/report", response_class=PlainTextResponse)
    async def api_report(project_id: str) -> PlainTextResponse:
        project = _open(project_id)
        if not project.exists(P.REPORT):
            raise HTTPException(404, "REPORT.md is not in this sandbox yet")
        return PlainTextResponse(
            project.read_text(P.REPORT), media_type="text/markdown; charset=utf-8"
        )

    @app.get("/v1/projects/{project_id}/usage")
    async def api_usage(project_id: str, recompute: bool = False) -> JSONResponse:
        project = _open(project_id)
        if recompute or not project.exists(P.USAGE):
            return JSONResponse(project.recompute_usage())
        report = project.read_json(P.USAGE)
        if report.get("format") not in (
            "storyatom.usage/v4",
            "storyatom.usage/v3",
            "storyatom.usage/v2",
        ) or "invoice" not in report:
            report = project.recompute_usage()
        return JSONResponse(report)

    # ---- starting a run -------------------------------------------------

    async def _run_job(
        project_id: str,
        waves: list[str],
        gate_waves: tuple[str, ...],
        frame_budget: int | None = None,
    ) -> None:
        running.add(project_id)
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
            await run_waves(
                cfg, project, waves=waves, gate_waves=gate_waves,
                # Passed rather than left to be read back off the project,
                # because this is the budget the SUBMISSION named and the job is
                # the run. They are the same value today — the submission wrote
                # it to status.json a moment ago — and they stop being the same
                # value the first time somebody re-queues a project at a
                # different size, which is the case this argument exists for.
                frame_budget=frame_budget,
                on_event=lambda event: log.info("%s %s", project_id, event),
            )
        except Exception as e:  # noqa: BLE001 - a queued job has nowhere else to report
            log.exception("Run failed %s", project_id)
            try:
                SandboxProject.open(cfg.sandbox_root, project_id).update_status(
                    status="failed", error=str(e)[:1000]
                )
            except SandboxError:
                pass
        finally:
            running.discard(project_id)

    @app.post("/v1/projects")
    async def create_project(
        background: BackgroundTasks,
        name: str = Form(...),
        creative_freedom: str = Form("balanced"),
        scope: str = Form("full-feature"),
        # Blank is how a submission says it has no budget, which is what every
        # submission said before this field existed. A value that is not a whole
        # number is a 400 rather than a silent zero: a job submitted at 400
        # frames that quietly ran uncapped is a job nobody can account for
        # afterwards, and it looks exactly like one nobody budgeted.
        frame_budget: str = Form(""),
        waves: str = Form("all"),
        gate: str = Form(""),
        files: list[UploadFile] = File(...),
    ) -> JSONResponse:
        if not files:
            raise HTTPException(400, "At least one file required")
        if creative_freedom not in ("strict", "balanced", "creative"):
            raise HTTPException(400, "Invalid creative_freedom")
        if scope not in ("full-feature", "feature-length", "short-film", "comic", "trailer"):
            raise HTTPException(400, "Invalid scope")
        try:
            budget = resolve_frame_budget(frame_budget)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        wave_plan = waves_for(waves)
        gate_plan = gates_for(gate, cfg)

        project = SandboxProject.create(
            cfg.sandbox_root,
            name,
            creative_freedom=creative_freedom,
            scope=scope,
            frame_budget=budget,
            waves=wave_plan,
        )
        try:
            with tempfile.TemporaryDirectory() as td:
                tdir = Path(td)
                tmp_paths: list[Path] = []
                for uf in files:
                    raw = await uf.read()
                    if not raw:
                        continue
                    dest = tdir / (uf.filename or "upload.bin")
                    dest.write_bytes(raw)
                    tmp_paths.append(dest)
                if not tmp_paths:
                    raise HTTPException(400, "Empty upload")
                intake_files(project, tmp_paths, max_bytes=cfg.max_upload_bytes)
        except HTTPException:
            raise
        except Exception as e:
            project.update_status(status="failed", error=str(e)[:1000])
            raise HTTPException(400, str(e)) from e

        background.add_task(_run_job, project.project_id, wave_plan, gate_plan, budget)
        return JSONResponse(
            {
                "project_id": project.project_id,
                "status": "queued",
                "waves": wave_plan,
                "gates": list(gate_plan),
                "frame_budget": budget,
                "status_url": f"/v1/projects/{project.project_id}",
                "ui_url": f"/projects/{project.project_id}",
            },
            status_code=202,
        )

    @app.post("/submit", response_class=HTMLResponse)
    async def form_submit(
        background: BackgroundTasks,
        name: str = Form(...),
        creative_freedom: str = Form("balanced"),
        scope: str = Form("full-feature"),
        frame_budget: str = Form(""),
        waves: str = Form("all"),
        gate: str = Form(""),
        files: list[UploadFile] = File(...),
    ) -> HTMLResponse:
        resp = await create_project(
            background, name, creative_freedom, scope, frame_budget, waves, gate, files
        )
        pid = json.loads(resp.body)["project_id"]
        return HTMLResponse(
            f'<html><head><meta http-equiv="refresh" content="0;url=/projects/{pid}"></head>'
            f"<body>Created {pid}. <a href='/projects/{pid}'>Continue</a></body></html>"
        )

    return app


# --------------------------------------------------------------------------- #
# Reading the sandbox
# --------------------------------------------------------------------------- #

def _map_index(project: SandboxProject) -> list[dict[str, str]]:
    """Every projected page, by type then cid.

    Read off the directory rather than out of the store, because the map is a
    projection and the question this answers is what has been projected. A
    listing taken from the store would show pages that do not exist yet.
    """
    root = project.root / P.MAP_DIR
    if not root.is_dir():
        return []
    pages: list[dict[str, str]] = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        for page in sorted(folder.glob("*.md")):
            pages.append({"type": folder.name, "cid": page.stem})
    return pages


def _gates(project: SandboxProject) -> list[dict[str, Any]]:
    """Every gate this project has written, and whether a person released it."""
    root = project.root / P.GATES_DIR
    if not root.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # Said out loud. A gate file nobody can read has released nothing,
            # and reporting it as absent would let a run look ungated.
            rows.append({"wave": path.stem, "unreadable": True})
            continue
        rows.append(
            {
                "wave": stored.get("wave") or path.stem,
                "resumed": bool(stored.get("resumed")),
                "opened_at": stored.get("opened_at", ""),
                "new_nodes": len(stored.get("node_cids") or []),
                "dangling": len(stored.get("dangling") or []),
                "unclaimed": len(stored.get("unclaimed") or []),
            }
        )
    return rows


app = create_app()
