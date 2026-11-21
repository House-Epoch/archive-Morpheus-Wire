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


def test_dropped_images_assign_directly_to_graph_and_never_route_to_story_atom(project: Path) -> None:
    from PIL import Image
    from pipeline.storyatom.adapter import select_intake_files, stage1_complete
    from pipeline.storyatom.graph_edit import upsert_node

    box = project / "references" / "dropbox"
    box.mkdir(parents=True, exist_ok=True)
    portrait = box / "cast_mei_ref.png"
    Image.new("RGB", (64, 64), (120, 80, 60)).save(portrait)

    chat.record(
        project,
        "user",
        "Use this portrait for Mei and keep her in period clothing.",
        attachments=[{"kind": "image", "path": "references/dropbox/cast_mei_ref.png"}],
    )
    upsert_node(
        project,
        "cast_mei",
        "cast",
        {
            "name": "Mei",
            "appearance": "Young East Asian woman, warm brown eyes, dark wavy hair",
            "wardrobe": "Dark crimson silk hanfu with silver orchid embroidery",
            "reference_image": "references/dropbox/cast_mei_ref.png",
        },
    )
    upsert_node(project, "loc_pavilion", "location", {"name": "Lu Xian Pavilion"})
    upsert_node(project, "chr_0001", "chr", {"line": "Mei enters the pavilion."})

    form = chat.apply_story_form(project, {"creative_freedom": "balanced"})
    assert "references/dropbox/cast_mei_ref.png" not in form["sources"]
    intake = [p.relative_to(project.resolve()).as_posix() for p in select_intake_files(project)]
    assert "references/dropbox/cast_mei_ref.png" not in intake
    assert (project / "references" / "cast" / "cast_mei.png").is_file()
    assert (project / "references" / "cast" / "cast_mei_source.png").is_file()

    # Conversational seed nodes alone must not trick stage1_complete into skipping Story Atom.
    sandbox = next((project / "story_atom").iterdir())
    assert stage1_complete(sandbox, "trailer") is False


def test_top_bar_model_drives_story_atom_and_local_cli_manager_without_xai_fallback(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.local_workspace_registry import set_global_model_config
    from pipeline.context_primer import generate_project_manifest_md
    from pipeline.llm.local_cli_adapters import LocalCLIManager
    from pipeline.storyatom.adapter import SubprocessStoryAtomEngine
    from pipeline.storyatom.graph_edit import upsert_node

    db_path = tmp_path / "workspace.sqlite3"
    monkeypatch.setenv("MORPHEUS_LOCAL_WORKSPACE_DB", str(db_path))
    set_global_model_config(db_path, "codex", "gpt-6-luna", "medium", 0)

    engine = SubprocessStoryAtomEngine()
    assert engine.model_selection["providerId"] == "codex"
    assert engine.model_selection["modelId"] == "gpt-6-luna"

    mgr = LocalCLIManager(config_path=tmp_path / "adapters.json")
    assert mgr.get_preferred_engine() == "codex"

    upsert_node(project, "chr_0001", "chr", {"line": "Mei watches the orchids."})
    ctx = chat.project_context(project)
    assert "Preliminary conversational seed beats" in ctx
    manifest_md = generate_project_manifest_md(project)
    assert "preliminary conversational seed beats" in manifest_md.lower()


