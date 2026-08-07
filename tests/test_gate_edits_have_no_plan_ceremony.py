"""A pre-approved gate edit is not offered the costed-plan tools.

Telling the model not to route text edits through plan_preview/plan_commit
failed twice — once in the execute prompt, once in m_core.md. It kept calling
them, and the failure is silent: plan_edit resolves references to FRAMES, so
prose on a world/story/beat node resolves to nothing, and plan_commit then
rejects its own empty preview. Live, across three attempts:

    the plan preview flagged missing references on the synopsis and beat text,
    then the commit failed because the preview expired

So the tool is withheld rather than argued about. The money guard is unchanged:
it lives in require_spend_authorization at render time, not in plan_preview.
"""

from __future__ import annotations

from pipeline.llm.project_tools import build_project_tools

CEREMONY = {"plan_preview", "plan_commit"}


def _names(**kwargs) -> set[str]:
    return {str(tool.get("name") or "") for tool in build_project_tools(**kwargs)}


def test_ceremony_is_present_by_default() -> None:
    """Ordinary chat turns keep it — costed work still previews and commits."""
    assert CEREMONY <= _names()


def test_ceremony_can_be_withheld() -> None:
    assert not (CEREMONY & _names(allow_plan_ceremony=False))


def test_withholding_the_ceremony_keeps_the_graph_writers() -> None:
    """The point is to leave exactly one obvious way to apply a text edit."""
    names = _names(allow_plan_ceremony=False)
    assert "update_graph_node" in names
    assert "update_graph_nodes" in names


def test_withholding_the_ceremony_keeps_the_render_tools() -> None:
    """A gate edit may still legitimately ask for a re-render.

    Those carry their own spend gate, so removing the plan tools does not
    remove the money control.
    """
    names = _names(allow_plan_ceremony=False)
    assert "regenerate_frame_image" in names
    assert "update_entity_reference_and_propagate" in names


def test_read_only_tools_never_include_mutators_either() -> None:
    """The two flags compose rather than interfering."""
    names = _names(allow_mutations=False, allow_plan_ceremony=False)
    assert not (CEREMONY & names)
    assert "update_graph_node" not in names
    assert "get_graph_node" in names
