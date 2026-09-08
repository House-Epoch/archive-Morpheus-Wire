from __future__ import annotations

import asyncio
import json
from pathlib import Path

from PIL import Image

from pipeline.handlers import HANDLER_REGISTRY
from pipeline.handlers.directed_frame import DirectedFrameHandler
from pipeline.media.frame_director import direct_frame
from pipeline.storyatom.graph_handle import open_story_atom_graph


def _image(path: Path, value: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (value, value + 10, value + 20)).save(path)
    return path


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    graph_dir = project / "story_atom" / "sa_project" / "graph"
    graph_dir.mkdir(parents=True)
    nodes = []
    for index in range(1, 4):
        cid = f"frame_{index:04d}"
        nodes.extend(
            [
                {
                    "cid": cid,
                    "fields": {
                        "delivery_order": index,
                        "scene_id": "scene_0001",
                        "beat_id": f"beat_{index:04d}",
                        "composition": f"shot {index}",
                    },
                },
                {
                    "cid": f"image_{cid}",
                    "fields": {"of": cid, "prompt": f"authored frame {index}"},
                },
            ]
        )
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"projectScope": "film", "projectScopes": ["film"]}),
        encoding="utf-8",
    )

    sa = open_story_atom_graph(project)
    for index in (1, 2):
        cid = f"frame_{index:04d}"
        image = _image(project / "frames" / "composed" / f"{cid}_gen.png", 30 * index)
        sa.stamp_image(
            cid,
            image_artifact_id=image.relative_to(project).as_posix(),
        )
    sa.save_production()
    return project


class _DirectorClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def generate_json_with_images(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "render_guidance": (
                "Continue the established cool window light and preserve the actor's "
                "screen-left eyeline while tightening the intended composition."
            ),
            "reference_frame_ids": ["frame_0002", "frame_future"],
            "changes": ["Carry the visible eyeline from the immediately prior shot."],
            "reason": "frame_0002 is the closest continuity anchor",
        }


def test_director_sees_prior_media_and_selects_only_real_prior_frames(tmp_path: Path) -> None:
    project = _project(tmp_path)
    mandatory = _image(project / "locations" / "variants" / "loc_room_north.png", 100)
    client = _DirectorClient()
    authored = "STYLE\nSHOT: medium close-up of the authored event."

    result = asyncio.run(
        direct_frame(
            project,
            frame_id="frame_0003",
            authored_prompt=authored,
            required_reference_images=[mandatory],
            client=client,
        )
    )

    assert result.applied is True
    assert result.submitted_prompt.startswith(authored)
    assert "FRAME DIRECTOR VISUAL CONTINUITY" in result.submitted_prompt
    assert result.reference_frame_ids == ("frame_0002",)
    assert len(result.reference_paths) == 1
    assert result.reference_paths[0].is_file()
    assert "/reports/frame_director/selected/frame_0003/" in result.reference_paths[0].as_posix()
    assert result.callsheets and result.callsheets[0].is_file()

    call = client.calls[0]
    attached = [Path(path) for path in call["image_paths"]]
    # Immediately previous frame is supplied at full resolution, the callsheet
    # supplies wider temporal context, and Story Atom-bound plates remain visible.
    assert any(path.name == "frame_0002_gen.png" for path in attached)
    assert any("prior_01.jpg" in path.name for path in attached)
    assert mandatory in attached
    assert "frame_0001" in call["prompt"] and "frame_0002" in call["prompt"]


def test_production_frame_route_is_directed() -> None:
    assert HANDLER_REGISTRY["frame"] is DirectedFrameHandler
