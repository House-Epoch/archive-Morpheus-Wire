from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.llm import director_chat as chat


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "source_files").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({
        "id": "proj_test", "name": "Untitled", "slug": "untitled", "created_at": "", "updated_at": "",
        "scope": "film", "media_style": "live_clear", "aspect_ratio": "16:9", "creative_freedom": "balanced",
        "current_phase": "init", "phases": {"world": {"status": "pending"}}, "meta": {},
    }), encoding="utf-8")
    return root


def test_record_and_history_round_trip(project: Path) -> None:
    chat.record(project, "user", "hello", attachments=[{"path": "references/dropbox/a.png", "kind": "image"}])
    chat.record(project, "assistant", "hi there", model="Codex · GPT-6.1 Sol")
    # A torn trailing line must not hide earlier messages.
    with (project / chat.TRANSCRIPT).open("a", encoding="utf-8") as handle:
        handle.write('{"role": "assistant", "content": "trunc')
    messages = chat.history(project)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["attachments"][0]["kind"] == "image"


def test_record_rejects_unknown_role(project: Path) -> None:
    with pytest.raises(chat.DirectorChatError):
        chat.record(project, "system", "nope")


def test_requires_existing_project(tmp_path: Path) -> None:
    with pytest.raises(chat.DirectorChatError):
        chat.history(tmp_path)


def test_attach_copies_into_dropbox_without_overwriting(project: Path, tmp_path: Path) -> None:
    src = tmp_path / "Elena photo!.JPG"
    src.write_bytes(b"jpeg")
    first = chat.attach(project, [str(src)])[0]
    second = chat.attach(project, [str(src)])[0]
    assert first["kind"] == "image"
    assert first["path"].startswith("references/dropbox/")
    assert first["path"] != second["path"]
    assert (project / second["path"]).read_bytes() == b"jpeg"


def test_split_and_validate_actions() -> None:
    raw = (
        "Here is the plan.\n```morpheus-actions\n"
        '[{"type":"update_brief","name":"Neon Bazaar","scope":"podcast","media_style":"neon noir","aspect_ratio":"21:9"},'
        '{"type":"run_stage","stage":"world"},{"type":"run_stage","stage":"video"},'
        '{"type":"request_approval","stage":"video","title":"Render block 1"},{"type":"delete_everything"}]\n```'
    )
    reply, actions = chat.split_actions(raw)
    assert reply == "Here is the plan."
    valid = chat.validate_actions(actions)
    assert valid[0] == {"type": "update_brief", "name": "Neon Bazaar", "look": "neon noir"}
    # Paid stages can only be requested, never run directly.
    assert {"type": "run_stage", "stage": "world"} in valid
    assert not any(a["type"] == "run_stage" and a["stage"] == "video" for a in valid)
    assert any(a["type"] == "request_approval" and a["stage"] == "video" for a in valid)
    assert not any(a["type"] == "delete_everything" for a in valid)


def test_apply_brief_updates_manifest_and_context(project: Path) -> None:
    chat.apply_brief(project, {"type": "update_brief", "name": "Neon Bazaar", "premise": "A courier steals a voice.",
                               "scope": "trailer", "look": "neon noir"})
    manifest = json.loads((project / "project.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "Neon Bazaar"
    assert manifest["scope"] == "trailer"
    assert manifest["meta"]["conversation_context"] == {"premise": "A courier steals a voice.", "look": "neon noir"}
    assert (project / "source" / "raw_prompt.txt").read_text(encoding="utf-8") == "A courier steals a voice."
    chat.apply_brief(project, {"type": "update_brief", "synopsis": "She steals it at the lock.", "notes": "Keep it under 30 seconds. Live action."})
    manifest = json.loads((project / "project.json").read_text(encoding="utf-8"))
    context = manifest["meta"]["conversation_context"]
    assert context["synopsis"] == "She steals it at the lock."
    assert context["notes"] == "Keep it under 30 seconds. Live action."
    assert context["premise"] == "A courier steals a voice."
    markdown = (project / "project_manifest.md").read_text(encoding="utf-8")
    assert "She steals it at the lock." in markdown
    assert "Keep it under 30 seconds. Live action." in markdown
    assert "**Scope**: `trailer`" in markdown


def test_prompt_keeps_newest_turns_within_budget(project: Path) -> None:
    for i in range(80):
        chat.record(project, "user" if i % 2 == 0 else "assistant", f"turn {i} " + "x" * 400)
    prompt = chat.build_prompt(project, chat.history(project), 12_000)
    assert len(prompt) < 14_000
    assert "turn 79" in prompt
    assert "earlier messages omitted" in prompt
    assert "morpheus-actions" in prompt


def test_errors_are_not_sent_back_as_context(project: Path) -> None:
    chat.record(project, "error", "OAuth session expired")
    chat.record(project, "user", "try again")
    prompt = chat.build_prompt(project, chat.history(project), 20_000)
    assert "OAuth" not in prompt
    assert "Creator: try again" in prompt


def test_provider_commands_carry_model_and_effort() -> None:
    root = Path("D:/films/neon")
    claude = chat.PROVIDERS["claude"]
    cmd, stdin = chat.provider_command(claude, "claude", "claude-opus-5-5", "high", "PROMPT", [], root)
    assert stdin == "PROMPT" and "PROMPT" not in cmd
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert "--strict-mcp-config" in cmd

    codex = chat.PROVIDERS["codex"]
    cmd, stdin = chat.provider_command(codex, "codex", "gpt-6.1-sol", "low", "PROMPT", [Path("a.png")], root)
    assert cmd[-1] == "-" and stdin == "PROMPT"
    assert 'model_reasoning_effort="low"' in cmd
    assert cmd[cmd.index("-i") + 1] == "a.png"

    agy = chat.PROVIDERS["agy"]
    cmd, stdin = chat.provider_command(agy, "agy", "gemini-3.8-flash", "high", "PROMPT", [], root)
    assert stdin is None and cmd[cmd.index("--model") + 1] == "gemini-3.8-flash-high"


def test_every_agent_works_in_the_project_folder_but_cannot_start_paid_media() -> None:
    root = Path("D:/films/neon")
    commands = {pid: chat.provider_command(provider, pid, "", "", "PROMPT", [], root)[0]
                for pid, provider in chat.PROVIDERS.items()}
    claude = commands["claude"]
    assert claude[claude.index("--permission-mode") + 1] == "acceptEdits"
    assert {"Write", "Edit", "Bash"} <= set(claude) and "Bash(higgsfield:*)" in claude
    assert commands["codex"][commands["codex"].index("--sandbox") + 1] in ("workspace-write", "danger-full-access")
    assert commands["codex"][commands["codex"].index("-C") + 1] == str(root)
    assert commands["agy"][commands["agy"].index("--mode") + 1] == "accept-edits"
    grok = commands["grok"]
    assert grok[grok.index("--cwd") + 1] == str(root) and "Bash(higgsfield:*)" in grok
    assert "--yolo" in commands["kimi"]


def test_effort_mapping() -> None:
    assert chat.resolve_effort(chat.PROVIDERS["claude"], "max") == "max"
    assert chat.resolve_effort(chat.PROVIDERS["codex"], "max") == "xhigh"
    assert chat.resolve_effort(chat.PROVIDERS["agy"], "max") == "high"
    assert chat.resolve_effort(chat.PROVIDERS["kimi"], "high") == ""


def test_send_records_error_when_cli_fails(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")

    def boom(*_args, **_kwargs):
        raise chat.DirectorChatError("login required")

    monkeypatch.setattr(chat, "run_cli", boom)
    result = chat.send(project, provider_id="codex", model="gpt-6.1-sol", effort="low", text="hello")
    assert result["ok"] is False and result["error"] == "login required"
    assert [m["role"] for m in chat.history(project)] == ["user", "error"]


def test_send_applies_brief_and_returns_stage_actions(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")
    monkeypatch.setattr(chat, "run_cli", lambda *a, **k: (
        'On it.\n```morpheus-actions\n[{"type":"update_brief","name":"Neon Bazaar"},{"type":"run_stage","stage":"world"}]\n```'))
    result = chat.send(project, provider_id="codex", model="unknown-model", effort="max", text="go")
    assert result["ok"] is True
    assert result["message"]["content"] == "On it."
    assert result["message"]["model"] == "Codex · GPT-6.1 Sol"
    assert result["actions"][-1] == {"type": "run_stage", "stage": "world"}
    assert json.loads((project / "project.json").read_text(encoding="utf-8"))["name"] == "Neon Bazaar"


def test_continue_turn_answers_activity_without_a_creator_message(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")
    seen: dict[str, str] = {}

    def fake_run(cmd, stdin_text, cwd, timeout):
        seen["prompt"] = stdin_text
        return "World is in: three cast members. Writing scenes next."

    monkeypatch.setattr(chat, "run_cli", fake_run)
    chat.record(project, "activity", "World finished.")
    result = chat.send(project, provider_id="codex", model="gpt-6.1-sol", effort="low", text="", continue_turn=True)
    assert result["ok"] and result["user"] is None
    assert [m["role"] for m in chat.history(project)] == ["activity", "assistant"]
    assert "Studio: World finished." in seen["prompt"]


def test_set_cover_only_accepts_project_images(project: Path, tmp_path: Path) -> None:
    from PIL import Image

    src = tmp_path / "cover.jpg"
    Image.new("RGB", (20, 30), "purple").save(src)
    att = chat.attach(project, [str(src)])[0]
    assert chat.set_cover(project, att["path"]) == {"cover": "project_cover.png", "source": "upload"}
    assert (project / "project_cover.png").is_file()
    assert (project / "project_cover.png.receipt.json").is_file()
    with pytest.raises(chat.DirectorChatError):
        chat.set_cover(project, "../outside.png")


def _story(project: Path) -> None:
    (project / "story_context.json").write_text(json.dumps({
        "cast": {"cast_courier": {"cid": "cast_courier", "name": "The Courier", "description": "A runner"}},
        "locations": {"loc_market": {"cid": "loc_market", "name": "the market"},
                      "subloc_market_stall": {"cid": "subloc_market_stall", "name": "the stall"}},
        "props": {},
        "events": [{"cid": f"chr_000{i}", "seq": i, "line": f"cast_courier runs through loc_market past subloc_market_stall {i}"}
                   for i in range(1, 5)],
    }), encoding="utf-8")


def test_context_names_entities_and_lists_story_moments(project: Path) -> None:
    _story(project)
    context = chat.project_context(project)
    assert "Cast: The Courier — A runner" in context
    assert "chr_0001: The Courier runs through the market past the stall 1" in context
    (project / "references" / "cast").mkdir(parents=True)
    (project / "references" / "cast" / "cast_courier.png").write_bytes(b"png")
    assert "cast_plates=1" in chat.project_context(project)


def test_set_cut_keeps_existing_moments_in_story_order(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.directing.cut import read_cut, select_events

    _story(project)
    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")
    monkeypatch.setattr(chat, "run_cli", lambda *a, **k: (
        'Four beats.\n```morpheus-actions\n[{"type":"set_cut","moments":["chr_0004","chr_0002"]}]\n```'))
    result = chat.send(project, provider_id="codex", model="", effort="", text="cut it")
    assert result["actions"] == [{"type": "set_cut", "moments": ["chr_0002", "chr_0004"]}]
    assert read_cut(project) == ["chr_0002", "chr_0004"]
    events = json.loads((project / "story_context.json").read_text(encoding="utf-8"))["events"]
    assert [e["cid"] for e in select_events(project, events)] == ["chr_0002", "chr_0004"]
    assert "* chr_0002" in chat.project_context(project)


def test_without_a_cut_every_moment_renders(project: Path) -> None:
    from pipeline.directing.cut import select_events

    events = [{"cid": "chr_0001"}, {"cid": "chr_0002"}]
    assert select_events(project, events) == events


def test_a_stopped_stage_reaches_the_director_but_turn_errors_do_not(project: Path) -> None:
    chat.record(project, "error", "The model did not answer within 60 seconds.")
    chat.record(project, "error", "Storyboard frames stopped: handoff is stale.", stage="frames")
    prompt = chat.build_prompt(project, chat.history(project), 60000)
    assert "Studio: Storyboard frames stopped: handoff is stale." in prompt
    assert "did not answer" not in prompt


def test_generate_cover_becomes_a_paid_cover_card(project: Path) -> None:
    # Cover art is a paid render: the director proposes it and the creator approves the card.
    assert chat.validate_actions([
        {"type": "generate_cover"},
        {"type": "generate_cover", "prompt": "  Mara on the harbor wall  ", "force": True},
        {"type": "request_approval", "stage": "cover", "title": "A new cover", "use_ingredients": False},
    ]) == [
        {"type": "request_approval", "stage": "cover", "title": "Cover art",
         "summary": "Render the project's cover art from its cast, places and look (one image).",
         "prompt": "", "use_ingredients": True},
        {"type": "request_approval", "stage": "cover", "title": "Cover art",
         "summary": "Render the project's cover art from its cast, places and look (one image).",
         "prompt": "Mara on the harbor wall", "use_ingredients": True},
        {"type": "request_approval", "stage": "cover", "title": "A new cover", "summary": "", "prompt": "",
         "use_ingredients": False},
    ]
    assert "Cover art: none yet" in chat.build_prompt(project, [], 60000)


def test_request_cover_saves_what_the_cover_stage_renders(project: Path) -> None:
    saved = chat.request_cover(project, "A lantern on black water", use_ingredients=True)
    # No style moodboard yet, so the cover is a first image from the words alone.
    assert saved["plan"]["route"] == "base" and saved["plan"]["model"] == "text2image_soul_v2"
    request = json.loads((project / "covers" / "request.json").read_text(encoding="utf-8"))
    assert request["prompt"] == "A lantern on black water" and request["source"] == "prompted"


def test_first_dropped_song_becomes_track_a1(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr("pipeline.media.audio_tracks.list_audio_tracks", lambda root: [])

    def fake_set(root: Path, source: Path, bpm: float = 120.0) -> dict[str, object]:
        calls.append(Path(source).as_posix())
        return {"track": "A1", "name": "song.mp3", "blocks": [1]}

    monkeypatch.setattr("pipeline.media.audio_tracks.set_master_audio", fake_set)
    track = chat.adopt_dropped_audio(project, [{"kind": "audio", "path": "references/dropbox/song.mp3"}])
    assert track is not None and track["name"] == "song.mp3"
    assert calls[0].endswith("references/dropbox/song.mp3")
    assert any("Track A1" in m["content"] for m in chat.history(project))
    monkeypatch.setattr("pipeline.media.audio_tracks.list_audio_tracks", lambda root: [{"track": "A1"}])
    assert chat.adopt_dropped_audio(project, [{"kind": "audio", "path": "references/dropbox/other.mp3"}]) is None
    assert len(calls) == 1


def test_every_turn_is_primed_with_the_contract_and_the_manifest(project: Path) -> None:
    chat.record(project, "user", "hello")
    prompt = chat.build_prompt(project, chat.history(project), chat.STDIN_CONTEXT_CHARS)
    assert "the creator's co-director" in prompt and "generate_cover" in prompt
    assert (project / "agent.md").is_file() and (project / "project_manifest.md").is_file()
    assert "Creator: hello" in prompt
    # A command-line prompt points the agent at the files instead of carrying them.
    short = chat.build_prompt(project, chat.history(project), chat.ARGV_CONTEXT_CHARS)
    assert "read `agent.md`" in short and "Creator: hello" in short and len(short) <= chat.ARGV_CONTEXT_CHARS
    context = chat.project_context(project)
    assert "Media style prefix" in context
    assert "Cover art:" in context


def test_brief_records_the_agreed_running_time(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.local_media_state import agreed_video_duration_seconds

    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_MEDIA_DURATION_LIMIT_SECONDS", raising=False)

    valid = chat.validate_actions([{"type": "update_brief", "duration_sec": 20}, {"type": "update_brief", "duration_sec": "long"}])
    assert valid == [{"type": "update_brief", "duration_sec": 20.0}]
    chat.apply_brief(project, valid[0])
    assert agreed_video_duration_seconds(project) == 20.0


def test_a_direct_higgsfield_call_from_the_agent_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import subprocess

    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    guard = chat.paid_media_guard()
    name = "higgsfield.cmd" if os.name == "nt" else "higgsfield"
    result = subprocess.run([str(guard / name), "generate", "create", "seedance_2_5"], capture_output=True, text=True)
    assert result.returncode == 3 and "request_approval" in result.stderr


def test_the_top_bar_model_is_the_model_for_everything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.local_workspace_registry import get_global_model_config

    monkeypatch.setenv("MORPHEUS_LOCAL_WORKSPACE_DB", str(tmp_path / "workspace.sqlite3"))
    chat.use_model("grok", "", "high")
    assert {k: v for k, v in get_global_model_config(tmp_path / "workspace.sqlite3").items()
            if k in ("providerId", "modelId", "reasoningEffort")} == {"providerId": "grok", "modelId": "", "reasoningEffort": "high"}
    chat.use_model("codex", "gpt-6.1-sol", "max")  # Codex has no "max": it runs at xhigh
    assert get_global_model_config(tmp_path / "workspace.sqlite3")["reasoningEffort"] == "xhigh"


def test_graph_node_and_clip_edit_actions_in_director_chat(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.media.clip_edit import load_pending_clip_edit
    from pipeline.studio_view import studio_view

    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")
    monkeypatch.setattr(chat, "run_cli", lambda *a, **k: (
        'Graphed Elena and queued the surgical swap.\n'
        '```morpheus-actions\n'
        '[\n'
        '  {"type":"graph_node","cid":"cast_elena","node_type":"cast","fields":{"name":"Elena Vance","role":"Protagonist","wardrobe":"Crimson coat"},"body":"Lead courier."},\n'
        '  {"type":"request_approval","stage":"clip_edit","title":"Swap actor in chr_0001 (1.5s–3.5s)","summary":"Cuts 2.0s window + 0.5s handles and sends to Seedance 2.5.","node_id":"chr_0001","edit_start_sec":1.5,"edit_end_sec":3.5,"prompt":"Replace actor with Elena Vance","reference_images":["cast_elena"]}\n'
        ']\n```'
    ))
    result = chat.send(project, provider_id="codex", model="gpt-6.1-sol", effort="medium", text="Add Elena and swap her into clip 1")
    assert result["ok"] is True
    assert result["actions"][0]["type"] == "graph_node"
    assert result["actions"][0]["saved"] is True
    assert result["actions"][1]["type"] == "request_approval"
    assert result["actions"][1]["stage"] == "clip_edit"

    view = studio_view(project)
    elena = next((n for n in view["authoredGraph"] if n["id"] == "cast_elena"), None)
    assert elena is not None
    assert elena["title"] == "Elena Vance"
    assert elena["fields"]["wardrobe"] == "Crimson coat"

    pending = load_pending_clip_edit(project)
    assert pending is not None
    assert pending["node_id"] == "chr_0001"
    assert pending["edit_start_sec"] == 1.5
    assert pending["edit_end_sec"] == 3.5
    assert pending["reference_images"] == ["cast_elena"]



def test_cli_file_citations_never_reach_the_creator():
    from pipeline.llm.director_chat import split_actions

    reply, _ = split_actions('Fix those? :codex-file-citation{path="D:\\p\\frames\\storyboard.pdf" purpose="source"}\n\nDone.')
    assert reply == "Fix those?\n\nDone."
