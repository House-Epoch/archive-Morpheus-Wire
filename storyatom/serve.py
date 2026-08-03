"""FastAPI intake form + project service API."""

from __future__ import annotations

import asyncio
import logging
import tempfile
import json
import html
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from storyatom.config import Config, load_config
from storyatom.ingest.multi import ingest_files
from storyatom.pipeline import PipelineOrchestrator
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxError, SandboxProject
from storyatom.v12.publication import publication_is_current

log = logging.getLogger("storyatom.serve")


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or load_config()
    app = FastAPI(title="Story Atom", version="0.2.0")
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

    def _load_graph(project: SandboxProject) -> dict[str, Any] | None:
        if not publication_is_current(project):
            return None
        if project.exists(P.PROJECT_GRAPH):
            return project.read_json(P.PROJECT_GRAPH)
        if project.exists(P.STORY_ATOM):
            return project.read_json(P.STORY_ATOM)
        return None

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "storyatom"}

    @app.get("/", response_class=HTMLResponse)
    async def home() -> HTMLResponse:
        projects = SandboxProject.list_projects(cfg.sandbox_root)
        tpl = env.get_template("index.html")
        return HTMLResponse(tpl.render(projects=projects))

    @app.get("/projects/{project_id}", response_class=HTMLResponse)
    async def project_page(project_id: str, tab: str = "timeline") -> HTMLResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        status = project.read_json(P.STATUS) if project.exists(P.STATUS) else {}
        graph = _load_graph(project)
        wiki_model = project.read_json(P.WIKI_MODEL) if publication_is_current(project) and project.exists(P.WIKI_MODEL) else None
        allowed = {"timeline", "story_cells", "pipeline", "wiki"}
        if tab not in allowed:
            tab = "timeline"
        tpl = env.get_template("project.html")
        return HTMLResponse(
            tpl.render(
                project_id=project.project_id,
                status=status,
                tab=tab,
                graph=graph,
                wiki_model=wiki_model,
                has_graph=graph is not None,
                has_wiki=publication_is_current(project) and project.exists(P.PROJECT_WIKI_PDF),
            )
        )

    @app.get("/v1/projects")
    async def api_list_projects() -> JSONResponse:
        return JSONResponse({"projects": SandboxProject.list_projects(cfg.sandbox_root)})

    @app.get("/v1/projects/{project_id}")
    async def api_status(project_id: str) -> JSONResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        return JSONResponse(project.read_json(P.STATUS))

    @app.get("/v1/projects/{project_id}/graph")
    async def api_graph(project_id: str) -> FileResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        path = project.resolve(P.PROJECT_GRAPH)
        if not publication_is_current(project):
            raise HTTPException(404, "No currently accepted package")
        if not path.is_file():
            # fall back to plan alias
            alt = project.resolve(P.STORY_ATOM)
            if alt.is_file():
                return FileResponse(alt, media_type="application/json", filename="story_atom.json")
            raise HTTPException(404, "project_graph.json not ready")
        return FileResponse(path, media_type="application/json", filename="project_graph.json")

    @app.get("/v1/projects/{project_id}/story_atom")
    async def api_story_atom(project_id: str) -> FileResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        path = project.resolve(P.STORY_ATOM)
        if not publication_is_current(project):
            raise HTTPException(404, "No currently accepted package")
        if not path.is_file():
            path = project.resolve(P.PROJECT_GRAPH)
        if not path.is_file():
            raise HTTPException(404, "story_atom.json not ready")
        return FileResponse(path, media_type="application/json", filename="story_atom.json")

    @app.get("/v1/projects/{project_id}/wiki.pdf")
    async def api_wiki(project_id: str) -> FileResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        path = project.resolve(P.PROJECT_WIKI_PDF)
        if not publication_is_current(project) or not path.is_file():
            raise HTTPException(404, "project_wiki.pdf not ready")
        return FileResponse(path, media_type="application/pdf", filename="project_wiki.pdf")

    @app.get("/v1/projects/{project_id}/usage")
    async def api_usage(project_id: str, recompute: bool = False) -> JSONResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        if recompute or not project.exists(P.USAGE):
            report = project.recompute_usage()
        else:
            report = project.read_json(P.USAGE)
            if report.get("format") not in (
                "storyatom.usage/v4",
                "storyatom.usage/v3",
                "storyatom.usage/v2",
            ) or "invoice" not in report:
                report = project.recompute_usage()
        return JSONResponse(report)

    def _phase_plan(raw: str) -> list[str]:
        values = [part.strip() for part in (raw or "full").split(",") if part.strip()]
        try:
            return PipelineOrchestrator.normalize_phase_plan(values)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    async def _run_job(project_id: str, phases: list[str]) -> None:
        running.add(project_id)
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
            orch = PipelineOrchestrator(cfg, project)
            await orch.run(phases=phases)
        except Exception:
            log.exception("Background job failed %s", project_id)
        finally:
            running.discard(project_id)

    @app.post("/v1/projects")
    async def create_project(
        background: BackgroundTasks,
        name: str = Form(...),
        creative_freedom: str = Form("balanced"),
        scope: str = Form("full-feature"),
        phases: str = Form("full"),
        files: list[UploadFile] | None = File(None),
        project_mode: str = Form("extraction"),
        target_length: float | None = Form(None),
        target_unit: str | None = Form(None),
        density: str = Form("standard"),
        advanced_json: str | None = Form(None),
        original_brief: str | None = Form(None),
        confirm: bool = Form(False),
    ) -> JSONResponse:
        files = files or []
        if not files and not (project_mode == "original_authoring" and original_brief and original_brief.strip()):
            raise HTTPException(400, "At least one file required")
        if creative_freedom not in ("strict", "balanced", "creative"):
            raise HTTPException(400, "Invalid creative_freedom")
        if scope not in ("feature_film", "short_film", "cinematic_sequence", "episode", "comic_issue", "short_story", "trailer", "full-feature", "feature-length", "short-film", "comic"):
            raise HTTPException(400, "Invalid scope")
        if project_mode not in ("extraction", "adaptation", "original_authoring"):
            raise HTTPException(400, "Invalid project_mode")
        if density not in ("sparse", "standard", "dense", "custom"):
            raise HTTPException(400, "Invalid density")
        target_unit = target_unit or None
        if (target_length is None) != (target_unit is None):
            raise HTTPException(400, "target_length and target_unit must be supplied together")
        try:
            advanced = json.loads(advanced_json) if advanced_json else None
        except json.JSONDecodeError as exc:
            raise HTTPException(400, f"Invalid advanced_json: {exc.msg}") from exc
        ordered_phases = _phase_plan(phases)

        try:
            project = SandboxProject.create(
                cfg.sandbox_root, name, creative_freedom=creative_freedom, scope=scope,
                project_mode=project_mode, target_length={"value": target_length, "unit": target_unit} if target_length is not None else None,
                density=density, advanced=advanced, ordered_phases=ordered_phases,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if original_brief:
            project.update_status(original_brief=original_brief)
        tmp_paths: list[Path] = []
        try:
            with tempfile.TemporaryDirectory() as td:
                tdir = Path(td)
                for uf in files:
                    raw = await uf.read()
                    if not raw:
                        continue
                    dest = tdir / (uf.filename or "upload.bin")
                    dest.write_bytes(raw)
                    tmp_paths.append(dest)
                if not tmp_paths and original_brief:
                    dest = tdir / "original_brief.md"
                    dest.write_text(original_brief, encoding="utf-8")
                    tmp_paths.append(dest)
                if not tmp_paths:
                    raise HTTPException(400, "Empty upload")
                ingest_files(project, tmp_paths, max_bytes=cfg.max_upload_bytes)
        except HTTPException:
            raise
        except Exception as e:
            project.update_status(status="failed", error=str(e)[:1000])
            raise HTTPException(400, str(e)) from e

        if confirm:
            project.update_status(status="queued")
            background.add_task(_run_job, project.project_id, ordered_phases)
            response_status = "queued"
        else:
            project.update_status(status="awaiting_confirmation")
            response_status = "awaiting_confirmation"
        return JSONResponse(
            {
                "project_id": project.project_id,
                "status": response_status,
                "status_url": f"/v1/projects/{project.project_id}",
                "ui_url": f"/projects/{project.project_id}",
                "compiled_contract_summary": project.read_json(P.STATUS)["compiled_contract_summary"],
            },
            status_code=202,
        )

    @app.post("/submit", response_class=HTMLResponse)
    async def form_submit(
        background: BackgroundTasks,
        name: str = Form(...),
        creative_freedom: str = Form("balanced"),
        scope: str = Form("full-feature"),
        phases: str = Form("full"),
        files: list[UploadFile] | None = File(None),
        project_mode: str = Form("extraction"),
        target_length: float | None = Form(None),
        target_unit: str | None = Form(None),
        density: str = Form("standard"),
        advanced_json: str | None = Form(None),
        original_brief: str | None = Form(None),
    ) -> HTMLResponse:
        resp = await create_project(background, name, creative_freedom, scope, phases, files, project_mode, target_length, target_unit, density, advanced_json, original_brief, False)
        body = resp.body
        import json as _json

        data = _json.loads(body)
        pid = data["project_id"]
        summary = data["compiled_contract_summary"]
        return HTMLResponse(
            "<html><body><main><h1>Confirm compiled project contract</h1>"
            f"<pre>{html.escape(json.dumps(summary, indent=2))}</pre>"
            f"<form method='post' action='/projects/{pid}/confirm'><button type='submit'>Confirm and start pipeline</button></form>"
            f"<p><a href='/projects/{pid}'>Review project</a></p></main></body></html>"
        )

    @app.post("/projects/{project_id}/confirm", response_class=HTMLResponse)
    async def confirm_project(background: BackgroundTasks, project_id: str) -> HTMLResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as exc:
            raise HTTPException(404, str(exc)) from exc
        status = project.read_json(P.STATUS)
        if status.get("status") != "awaiting_confirmation":
            raise HTTPException(409, "Project is not awaiting confirmation")
        ordered = status.get("ordered_phases") or list(PipelineOrchestrator.PHASE_ORDER)
        project.update_status(status="queued")
        background.add_task(_run_job, project.project_id, ordered)
        return HTMLResponse(f'<html><head><meta http-equiv="refresh" content="0;url=/projects/{project_id}"></head><body>Starting.</body></html>')

    return app


app = create_app()
