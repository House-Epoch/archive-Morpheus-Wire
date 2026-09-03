from pathlib import Path

PROMPTS = Path(__file__).parents[1] / "agent_prompts" / "agents" / "blocking_agent"


def test_blocking_reuse_is_expected_on_continued_pictures() -> None:
    """Live 2026-09-02: three runs, 61 frames, zero reuse under the old optional 75% gate."""
    emit = " ".join((PROMPTS / "2_emit.md").read_text(encoding="utf-8").split())
    assert "nearest earlier" in emit
    assert "Emit `reuse` on every picture after the first in a chunk unless a cut breaks the chain" in emit
    assert "integer 50-100" in emit
    assert "Do not skip a nearer eligible picture" in emit
    assert '"reuse": {' in emit  # the worked answer shows one
    thinking = (PROMPTS / "3_thinking.md").read_text(encoding="utf-8")
    assert "reuse is the default inside a chunk, not the exception" in thinking
    assert "WRITE difference AS THE EDIT" in thinking
