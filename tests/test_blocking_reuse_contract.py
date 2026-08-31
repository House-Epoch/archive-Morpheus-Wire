from pathlib import Path


def test_blocking_reuse_requires_nearest_authored_predecessor() -> None:
    emit = (
        Path(__file__).parents[1]
        / "agent_prompts"
        / "agents"
        / "blocking_agent"
        / "2_emit.md"
    ).read_text(encoding="utf-8")

    normalized = " ".join(emit.split())
    assert "nearest earlier eligible" in normalized
    assert "Never emit a bare continuity flag" in normalized
    assert "Do not skip a nearer eligible picture" in normalized
