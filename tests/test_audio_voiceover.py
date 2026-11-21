from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.media import audio_tracks, voiceover
from pipeline.llm import director_chat as chat

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg not installed")


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True, timeout=120)


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "source_files").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({
        "id": "proj_audio", "name": "Audio", "slug": "audio", "created_at": "", "updated_at": "", "scope": "trailer",
        "media_style": "live_clear", "aspect_ratio": "16:9", "creative_freedom": "balanced", "current_phase": "init",
        "phases": {}, "meta": {},
    }), encoding="utf-8")
    return root


@needs_ffmpeg
def test_register_and_list_tracks(project: Path, tmp_path: Path) -> None:
    song = tmp_path / "song.wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=4", str(song))
    record = audio_tracks.register_audio_track(project, song, track="VO", name="Voiceover")
    assert record["path"] == "media/audio/song.wav" and record["duration_sec"] == pytest.approx(4.0, abs=0.1)
    assert [t["track"] for t in audio_tracks.list_audio_tracks(project)] == ["VO"]
    with pytest.raises(audio_tracks.AudioTrackError):
        audio_tracks.register_audio_track(project, song, track="B7")


@needs_ffmpeg
def test_set_master_audio_slices_and_registers_a1(project: Path, tmp_path: Path) -> None:
    (project / "references" / "dropbox").mkdir(parents=True)
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=110:duration=6", str(project / "references" / "dropbox" / "track.wav"))
    track = audio_tracks.set_master_audio(project, Path("references/dropbox/track.wav"))
    assert track["track"] == "A1" and track["kind"] == "music"
    assert [t["track"] for t in audio_tracks.list_audio_tracks(project)] == ["A1"]
    with pytest.raises(audio_tracks.AudioTrackError):
        audio_tracks.set_master_audio(project, tmp_path / "elsewhere.wav")


@needs_ffmpeg
def test_mix_lays_music_and_voice_under_the_picture(project: Path, tmp_path: Path) -> None:
    video = tmp_path / "cut.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=3:size=160x90:rate=10", "-pix_fmt", "yuv420p", str(video))
    music, voice = tmp_path / "music.wav", tmp_path / "voice.wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=10", str(music))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=880:duration=1.5", str(voice))
    audio_tracks.register_audio_track(project, music, track="A1")
    audio_tracks.register_audio_track(project, voice, track="VO", offset_sec=0.5)
    out = tmp_path / "mixed.mp4"
    audio_tracks.mix_tracks_under_video(video, audio_tracks.list_audio_tracks(project), project, out)
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out)],
                                      capture_output=True, text=True, check=True).stdout)
    assert {s["codec_type"] for s in probe["streams"]} == {"video", "audio"}
    assert float(probe["format"]["duration"]) == pytest.approx(3.0, abs=0.25)


def test_script_normalization_and_voice_resolution() -> None:
    lines = voiceover.normalize_script("In a city that never sleeps...\n\nOne courier runs.")
    assert [l["text"] for l in lines] == ["In a city that never sleeps...", "One courier runs."]
    voices = [{"id": "v1", "name": "Grady", "voice_type": "preset"}, {"id": "v2", "name": "Faye", "voice_type": "preset"}]
    resolved = voiceover.resolve_voices([{"text": "a", "voice": "faye"}, {"text": "b", "voice": ""}], voices)
    assert [r["voice_id"] for r in resolved] == ["v2", "v2"]
    with pytest.raises(voiceover.VoiceoverError, match="Unknown voice"):
        voiceover.resolve_voices([{"text": "a", "voice": "Nobody"}], voices)
    with pytest.raises(voiceover.VoiceoverError):
        voiceover.normalize_script([])


def test_voiceover_requires_approval(project: Path) -> None:
    voiceover.save_pending_script(project, [{"text": "One courier runs.", "voice": "Grady"}])
    with pytest.raises(voiceover.VoiceoverError, match="approval"):
        voiceover.generate_voiceover(project, authorized=False)


@needs_ffmpeg
def test_voiceover_renders_registers_vo_and_falls_back(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rendered = tmp_path / "rendered.mp3"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=500:duration=2", str(rendered))
    calls: list[list[str]] = []

    class FakeAdapter:
        def _run(self, binary, args, timeout=20):
            calls.append(args)
            if args[:2] == ["generate", "cost"]:
                return SimpleNamespace(returncode=0, stdout='{"credits": 0.23}', stderr="")
            if args[2] == "elevenlabs_v4":  # primary fails, turbo succeeds
                return SimpleNamespace(returncode=1, stdout="", stderr="busy")
            return SimpleNamespace(returncode=0, stdout=json.dumps({"result_url": rendered.as_uri()}), stderr="")

        _result_url = staticmethod(lambda payload: payload["result_url"])

        @staticmethod
        def _persist_result(url, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rendered, destination)
            return destination

    monkeypatch.setattr(voiceover, "_adapter", lambda: (FakeAdapter(), "higgsfield"))
    monkeypatch.setattr(voiceover, "list_voices", lambda **_: [{"id": "v1", "name": "Grady", "voice_type": "preset"}])
    voiceover.save_pending_script(project, [{"text": "One courier runs.", "voice": "Grady"}])
    result = voiceover.generate_voiceover(project, authorized=True)
    assert result["model"] == "elevenlabs_v4_turbo" and result["quoted_credits"] == 0.23
    dialogue = json.loads(calls[1][calls[1].index("--dialogue") + 1])
    assert dialogue == [{"text": "One courier runs.", "voice_id": "v1", "voice_type": "preset"}]
    assert [t["track"] for t in audio_tracks.list_audio_tracks(project)] == ["VO"]
    assert not (project / voiceover.PENDING_SCRIPT).exists()
    assert (project / voiceover.RECEIPTS).read_text(encoding="utf-8").count("elevenlabs_v4_turbo") == 1


def test_director_voiceover_card_saves_the_script(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voiceover, "list_voices", lambda: [{"id": "v1", "name": "Grady", "voice_type": "preset"}])
    monkeypatch.setattr(chat.CodexCLIAdapter, "locate_binary", lambda self: "codex")
    monkeypatch.setattr(chat, "run_cli", lambda *a, **k: (
        'Here is a VO.\n```morpheus-actions\n[{"type":"request_approval","stage":"voiceover","title":"Trailer VO",'
        '"script":[{"text":"One courier. One signal.","voice":"Grady"}]},'
        '{"type":"request_approval","stage":"voiceover","title":"Empty"}]\n```'))
    result = chat.send(project, provider_id="codex", model="gpt-6.1-sol", effort="low", text="add narration")
    assert [a["title"] for a in result["actions"]] == ["Trailer VO"]
    saved = json.loads((project / voiceover.PENDING_SCRIPT).read_text(encoding="utf-8"))
    assert saved["lines"] == [{"text": "One courier. One signal.", "voice": "Grady"}]


def test_mcp_voiceover_routes_through_chat_approval(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from mcp.morpheus_mcp_server import MorpheusMCPServer

    monkeypatch.setenv("MORPHEUS_DIRECTOR_CHAT", "1")
    server = MorpheusMCPServer()
    names = set(server.handler.tools)
    assert {"morpheus_list_voices", "morpheus_generate_voiceover", "morpheus_set_master_audio"} <= names
    result = asyncio.run(server._tool_generate_voiceover({"project_path_or_id": str(project), "script": ["Grady: Run."]}))
    assert result["status"] == "use_chat_action"
