from scripts.inventory_story_sources import _classify


def test_classify_v1_folder_without_nodes() -> None:
    names = ["owner/p/_fs/story_atom/old/world.json", "owner/p/_fs/story_atom/old/story.json"]
    assert _classify(names) == "sa_v1_legacy"


def test_classify_empty() -> None:
    assert _classify(["owner/p/_fs/project_manifest.json"]) == "empty"


