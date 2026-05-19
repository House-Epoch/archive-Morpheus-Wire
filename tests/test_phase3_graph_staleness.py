import os
from types import SimpleNamespace

from pipeline.phase3_graph_staleness import (
    phase_3_text_source_paths,
    phase_3_text_sources_newer_than_graph,
    resumed_graph_missing_world_lock,
)


def test_phase3_text_source_paths_include_existing_scene_drafts(tmp_path):
    creative = tmp_path / "creative_output"
    scenes = creative / "scenes"
    scenes.mkdir(parents=True)
    (creative / "manifest.md").write_text("manifest", encoding="utf-8")
    (creative / "creative_output.md").write_text("output", encoding="utf-8")
    (scenes / "scene_02_draft.md").write_text("scene 2", encoding="utf-8")
    (scenes / "notes.md").write_text("ignored", encoding="utf-8")

    paths = [path.relative_to(tmp_path).as_posix() for path in phase_3_text_source_paths(tmp_path)]

    assert paths == [
        "creative_output/manifest.md",
        "creative_output/creative_output.md",
        "creative_output/scenes/scene_02_draft.md",
    ]


def test_resumed_graph_missing_world_lock_counts_entities_with_missing_era(tmp_path):
    creative = tmp_path / "creative_output"
    creative.mkdir()
    (creative / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "///CAST: id=cast_mei | era=1980s",
                "///CAST: id=cast_lin | era=1980s",
                "///LOCATION: id=loc_shop | era=1980s",
                "///PROP: id=prop_flower | era=1980s",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    graph = SimpleNamespace(
        cast={
            "cast_mei": SimpleNamespace(identity=SimpleNamespace(era="")),
            "cast_lin": SimpleNamespace(identity=SimpleNamespace(era="1980s")),
        },
        locations={"loc_shop": SimpleNamespace(era="")},
        props={"prop_flower": SimpleNamespace(era="1980s")},
    )

    assert resumed_graph_missing_world_lock(tmp_path, graph) == 2


def test_phase3_text_sources_newer_than_graph_uses_newest_text_source(tmp_path):
    graph_dir = tmp_path / "graph"
    creative = tmp_path / "creative_output"
    scenes = creative / "scenes"
    graph_dir.mkdir()
    scenes.mkdir(parents=True)
    graph_path = graph_dir / "narrative_graph.json"
    output_path = creative / "creative_output.md"
    scene_path = scenes / "scene_01_draft.md"
    graph_path.write_text("{}", encoding="utf-8")
    output_path.write_text("output", encoding="utf-8")
    scene_path.write_text("scene", encoding="utf-8")
    os.utime(graph_path, (100, 100))
    os.utime(output_path, (110, 110))
    os.utime(scene_path, (120, 120))

    dirty, newest_path, newest_mtime, graph_mtime = phase_3_text_sources_newer_than_graph(tmp_path)

    assert dirty is True
    assert newest_path == scene_path
    assert newest_mtime == 120
    assert graph_mtime == 100
