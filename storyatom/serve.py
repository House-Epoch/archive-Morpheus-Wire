"""FastAPI intake form + project service API."""

from __future__ import annotations

import asyncio
import logging
import tempfile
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

log = logging.getLogger("storyatom.serve")


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config or load_config()
    app = FastAPI(title="Story Atom", version="0.1.0")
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

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "storyatom"}

    @app.get("/", response_class=HTMLResponse)
    async def home() -> HTMLResponse:
        tpl = env.get_template("index.html")
        return HTMLResponse(tpl.render())

    @app.get("/projects/{project_id}", response_class=HTMLResponse)
    async def project_page(project_id: str) -> HTMLResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        status = project.read_json(P.STATUS) if project.exists(P.STATUS) else {}
        tpl = env.get_template("project.html")
        return HTMLResponse(
            tpl.render(
                project_id=project.project_id,
                status=status,
                has_graph=project.exists(P.PROJECT_GRAPH),
                has_wiki=project.exists(P.PROJECT_WIKI_PDF),
            )
        )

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
        if not path.is_file():
            raise HTTPException(404, "project_graph.json not ready")
        return FileResponse(path, media_type="application/json", filename="project_graph.json")

    @app.get("/v1/projects/{project_id}/wiki.pdf")
    async def api_wiki(project_id: str) -> FileResponse:
        try:
            project = SandboxProject.open(cfg.sandbox_root, project_id)
        except SandboxError as e:
            raise HTTPException(404, str(e)) from e
        path = project.resolve(P.PROJECT_WIKI_PDF)
        if not path.is_file():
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
            if report.get("format") not in ("storyatom.usage/v3", "storyatom.usage/v2"):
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
        files: list[UploadFile] = File(...),
    ) -> JSONResponse:
        if not files:
            raise HTTPException(400, "At least one file required")
        if creative_freedom not in ("strict", "balanced", "creative"):
            raise HTTPException(400, "Invalid creative_freedom")
        if scope not in ("full-feature", "feature-length", "short-film", "comic", "trailer"):
            raise HTTPException(400, "Invalid scope")
        ordered_phases = _phase_plan(phases)

        project = SandboxProject.create(
            cfg.sandbox_root,
            name,
            creative_freedom=creative_freedom,
            scope=scope,
            ordered_phases=ordered_phases,
        )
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
                if not tmp_paths:
                    raise HTTPException(400, "Empty upload")
                ingest_files(project, tmp_paths, max_bytes=cfg.max_upload_bytes)
        except HTTPException:
            raise
        except Exception as e:
            project.update_status(status="failed", error=str(e)[:1000])
            raise HTTPException(400, str(e)) from e

        background.add_task(_run_job, project.project_id, ordered_phases)
        return JSONResponse(
            {
                "project_id": project.project_id,
                "status": "queued",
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
        phases: str = Form("full"),
        files: list[UploadFile] = File(...),
    ) -> HTMLResponse:
        resp = await create_project(background, name, creative_freedom, scope, phases, files)
        body = resp.body
        import json as _json

        data = _json.loads(body)
        pid = data["project_id"]
        return HTMLResponse(
            f'<html><head><meta http-equiv="refresh" content="0;url=/projects/{pid}"></head>'
            f"<body>Created {pid}. <a href='/projects/{pid}'>Continue</a></body></html>"
        )

    return app


app = create_app()
