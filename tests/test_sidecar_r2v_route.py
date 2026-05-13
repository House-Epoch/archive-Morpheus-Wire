from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.r2v import R2VRouteDependencies, create_r2v_router


@dataclass
class _DownsampleResult:
    dest: Path
    applied: bool

    def to_dict(self) -> dict:
        return {"dest": self.dest.as_posix(), "applied": self.applied}


def test_r2v_downsample_route_downsamples_and_syncs_applied_outputs(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    composed_dir = project_dir / "frames" / "composed"
    cast_dir = project_dir / "cast" / "composites"
    composed_dir.mkdir(parents=True)
    cast_dir.mkdir(parents=True)
    (composed_dir / "f_002.jpg").write_bytes(b"jpg")
    (composed_dir / "f_001.png").write_bytes(b"png")
    (cast_dir / "cast_b.jpg").write_bytes(b"jpg")
    calls: list[tuple[list[Path], Path, bool]] = []
    sync_calls: list[tuple[Path, str | Path]] = []

    def downsample_many(sources: list[Path], output_dir: Path, *, letterbox: bool) -> list[_DownsampleResult]:
        calls.append((sources, output_dir, letterbox))
        if letterbox:
            return [_DownsampleResult(output_dir / "cast_b.jpg", True)]
        return [
            _DownsampleResult(output_dir / "f_001.jpg", True),
            _DownsampleResult(output_dir / "f_002.jpg", False),
        ]

    async def sync_asset(project_dir_arg: Path, rel_path: str | Path) -> None:
        sync_calls.append((project_dir_arg, rel_path))

    app = FastAPI()
    app.include_router(
        create_r2v_router(
            R2VRouteDependencies(
                assert_project=lambda project_id: project_dir if project_id == "project-a" else project_dir,
                downsample_many=downsample_many,
                sync_project_asset_if_needed=sync_asset,
            )
        )
    )

    response = TestClient(app).post("/api/projects/project-a/r2v/downsample")

    assert response.status_code == 200
    assert response.json()["applied"] == 2
    assert response.json()["summary"] == "Downsampled 2 assets for r2v video generation."
    assert calls == [
        (
            [composed_dir / "f_001.png", composed_dir / "f_002.jpg"],
            project_dir / "frames" / "composed_video_input",
            False,
        ),
        (
            [cast_dir / "cast_b.jpg"],
            project_dir / "cast" / "composites_video_input",
            True,
        ),
    ]
    assert sync_calls == [
        (project_dir, "frames/composed_video_input/f_001.jpg"),
        (project_dir, "cast/composites_video_input/cast_b.jpg"),
    ]
