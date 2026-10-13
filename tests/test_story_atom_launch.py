import json
from pathlib import Path

import pytest

from core.local_project import LocalProject
from pipeline.llm import director_chat as chat
from pipeline.local_runner import LocalPipelineRunner


@pytest.fixture
def project(tmp_path: Path) -> Path:
    LocalProject.initialize(target_dir=tmp_path / "p", name="Lighthouse", scope="trailer",
                            media_style="live_clear", raw_prompt="A keeper finds a glowing bottle.")
    return tmp_path / "p"


def test_the_launch_form_is_validated() -> None:
    valid = chat.validate_actions([{"type": "launch_story_atom", "creative_freedom": "Creative",
                                    "expand_prompt": True, "dialogue_policy": " Keep lines verbatim. "},
                                   {"type": "launch_story_atom", "creative_freedom": "wild", "expand_prompt": "yes"}])
    assert valid == [{"type": "launch_story_atom", "creative_freedom": "creative", "expand_prompt": True,
                      "dialogue_policy": "Keep lines verbatim."}, {"type": "launch_story_atom"}]


def test_story_atom_sources_are_the_conversation_the_uploads_and_the_notes(project: Path) -> None:
    from pipeline.storyatom.adapter import select_intake_files

    chat.record(project, "user", "Make it wondrous; he once lost a son at sea.",
                attachments=[{"kind": "doc", "path": "references/dropbox/backstory.md"}])
    chat.record(project, "assistant", "Warm amber against cold blue dusk.")
    chat.record(project, "activity", "Scenes finished.")
    box = project / "references" / "dropbox"
    box.mkdir(parents=True, exist_ok=True)
    (box / "backstory.md").write_text("The keeper's son was lost in the 1962 storm.", encoding="utf-8")
    (box / "song.mp3").write_bytes(b"ID3")  # audio is the master track, not story source

    chat.apply_brief(project, {"type": "update_brief", "scope": "short_story", "media_style": "claymation"})
    form = chat.apply_story_form(project, {"creative_freedom": "strict", "dialogue_policy": "No lines."})

    assert form["creativeFreedom"] == "strict" and form["dialoguePolicy"] == "No lines."
    # The chat's project settings are the form's settings.
    launch = json.loads((project / "source_files" / "onboarding_config.json").read_text(encoding="utf-8"))
    assert launch["mediaStyle"] == "claymation" and launch["projectScope"] == "short_story"
    assert form["sources"] == ["source_files/pitch.md", "source_files/conversation.md", "references/dropbox/backstory.md"]
    conversation = (project / "source_files" / "conversation.md").read_text(encoding="utf-8")
    assert "**Creator:** Make it wondrous" in conversation and "**Director:** Warm amber" in conversation
    assert "Scenes finished" not in conversation and "references/dropbox/backstory.md" in conversation
    index = json.loads((project / "source_files" / "source_index.json").read_text(encoding="utf-8"))
    assert {d["authority"] for d in index["documents"].values()} == {"canonical"}
    # Story Atom's own intake reads every one of them; none is demoted.
    assert [p.relative_to(project.resolve()).as_posix() for p in select_intake_files(project)] == form["sources"]


def test_one_launch_runs_story_atom_through_to_the_shot_handoff(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    for name in ("run_stage_world", "run_stage_scenes", "run_stage_shots"):
        monkeypatch.setattr(LocalPipelineRunner, name, lambda self, progress=None, n=name: calls.append(n) or {"ok": True})
    result = LocalPipelineRunner(project).run_stage_story()
    assert calls == ["run_stage_world", "run_stage_scenes", "run_stage_shots"] and result["stage"] == "story"
