from scripts.inventory_story_sources import _classify


def test_classify_prefers_story_atom_v15() -> None:
    names = [
        "owner/p/_fs/story_atom/sa_abc/graph/project_graph.json",
        "owner/p/_fs/graph/narrative_graph.v5.json",
    ]
    assert _classify(names) == "sa_v15"


def test_classify_v1_folder_without_nodes() -> None:
    names = ["owner/p/_fs/story_atom/old/world.json", "owner/p/_fs/story_atom/old/story.json"]
    assert _classify(names) == "sa_v1_legacy"


def test_classify_sealed_v5() -> None:
    names = ["owner/p/_fs/graph/narrative_graph.v5.json", "owner/p/_fs/graph/story_source.json"]
    assert _classify(names) == "v5_only"


def test_classify_empty() -> None:
    assert _classify(["owner/p/_fs/project_manifest.json"]) == "empty"


def test_classify_pre_v5_filename_is_legacy() -> None:
    names = ["miles/graph/narrative_graph.json", "miles/graph/narrative_graph.parser_seed.json"]
    assert _classify(names) == "v5_only"
