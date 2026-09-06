"""Cold cloud hydration keeps long, owner-scoped Windows projects readable."""
from __future__ import annotations

import hashlib
import json

from core.windows_path import path_for_io
from pipeline.storyatom.v15_graph import load_project_graph, story_atom_graph_read_scope


def test_hydrated_graph_and_media_leaves_survive_long_project_paths(tmp_path):
    sandbox = tmp_path / ("owner_" + "a" * 62) / ("project_" + "b" * 84) / "story_atom" / ("sw_" + "c" * 84)
    graph_dir = path_for_io(sandbox / "graph", force=True)
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.feature-length.json").write_text(
        json.dumps({"nodes": [{"cid": "frame_scene_0001_0001", "fields": {"delivery_order": 1}}]}),
        encoding="utf-8",
    )
    media_dir = path_for_io(sandbox / "map" / "image", force=True)
    media_dir.mkdir(parents=True)
    (media_dir / "image_frame_scene_0001_0001.md").write_text(
        "---\nid: image_frame_scene_0001_0001\ntype: image\npicture: frame_scene_0001_0001\nprompt: A brass key on a wooden counter.\n---\n",
        encoding="utf-8",
    )
    assert len(str(sandbox / "graph" / "project_graph.feature-length.json")) > 260
    with story_atom_graph_read_scope():
        graph = load_project_graph(sandbox)
    assert graph is not None
    assert {row["cid"] for row in graph["nodes"]} == {"frame_scene_0001_0001", "image_frame_scene_0001_0001"}


def test_director_source_import_uses_exact_intake_on_long_hydrated_paths(tmp_path):
    from pipeline.directing.intent_authoring import _scratch_source
    project = tmp_path / ('owner_' + 'a' * 40) / ('project_' + 'b' * 80)
    sandbox = path_for_io(project / 'story_atom' / ('sw_' + 'c' * 80), force=True)
    for folder in ('graph', 'source', 'intake/raw'):
        (sandbox / folder).mkdir(parents=True)
    text = 'The clerk holds the same brass key.\n'
    raw = text.encode()
    manifest = {'files': [{'sandbox_path': 'intake/raw/source.txt', 'suffix': '.txt',
        'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}]}
    (sandbox / 'graph/project_graph.json').write_text('{"nodes":[]}', encoding='utf-8')
    (sandbox / 'source/grid.json').write_text('{"rows":[]}', encoding='utf-8')
    (sandbox / 'intake/manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    (sandbox / 'intake/raw/source.txt').write_bytes(raw)
    graph, grid, files = _scratch_source(project, 100_000)
    assert graph == {'nodes': []} and grid == {'rows': []}
    assert files == [{'name': 'source.txt', 'text': text, 'source_sha256': hashlib.sha256(raw).hexdigest()}]
