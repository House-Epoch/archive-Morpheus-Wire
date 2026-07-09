from __future__ import annotations

import ast
from pathlib import Path


CANONICAL_SCHEMA_CLASSES = {
    "WorldContext",
    "VisualDirection",
    "StorySpine",
    "ProjectNode",
    "CastIdentity",
    "CastNode",
    "LocationNode",
    "SubLocationNode",
    "PropNode",
    "SceneNode",
    "BeatNode",
    "FrameQCIssue",
    "FrameQCReport",
    "FrameNode",
    "CastPromptNode",
    "LocationPromptNode",
    "PropPromptNode",
    "FramePromptNode",
    "VideoPromptNode",
    "BeatPromptNode",
}


def test_schema_py_defines_only_canonical_node_classes() -> None:
    schema_path = Path(__file__).resolve().parents[1] / "pipeline" / "graph" / "schema.py"
    tree = ast.parse(schema_path.read_text(encoding="utf-8"))
    class_names = {
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }

    assert class_names == CANONICAL_SCHEMA_CLASSES


def test_schema_reexports_compatibility_support_types() -> None:
    import pipeline.graph.schema as schema

    for name in (
        "NarrativeGraph",
        "Provenance",
        "CastStateVariant",
        "PropStateVariant",
        "FrameCastVisible",
        "FramePropVisible",
        "FrameDialogueTurn",
        "FrameDialogueEnvironment",
        "VideoPromptDialogueTurn",
        "GraphEdge",
        "EdgeType",
        "Posture",
    ):
        assert hasattr(schema, name)
