"""Cover art: routing, the media ledger, the creator's covers, and the cover made before boards and clips."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from pipeline.directing import media_revision as revisions
from pipeline.local_media_state import LocalMediaLedger
from pipeline.local_runner import LocalPipelineRunner, LocalRunnerError
from pipeline.media import cover_art
from pipeline.media.reference_plates import GPT, NANO, SOUL2, Z_IMAGE
from tests.test_director_boards import _png


def _project(root: Path, *, plates: bool = True, moodboard: bool = True) -> Path:
    (root / "source_files").mkdir(parents=True)
    (root / "story_atom").mkdir()
    (root / "project.json").write_text(json.dumps({
        "id": "proj_cover", "name": "Harbor Light", "slug": "harbor_light", "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z", "scope": "film", "media_style": "live_clear", "aspect_ratio": "16:9",
        "current_phase": "world",
        "phases": {"world": {"status": "completed"}, "scenes": {"status": "pending"}, "shots": {"status": "pending"},
                   "media": {"status": "pending"}},
        "meta": {"conversation_context": {"premise": "Mara keeps the harbor light.", "look": "live action, dusk blue",
                                          "agreed_duration_seconds": 20}},
    }), encoding="utf-8")
    (root / "story_context.json").write_text(json.dumps({
        "project_id": "proj_cover", "name": "Harbor Light", "scope": "film", "media_style": "live_clear",
        "aspect_ratio": "16:9", "logline": "A keeper lights the way home.",
        "cast": {"cast_ned": {"name": "Ned"}, "cast_mara": {"name": "Mara", "appearance": "weathered coat"}},
        "locations": {"loc_cliff": {"name": "the cliff"}, "loc_harbor": {"name": "the stone harbor"}},
        "props": {"prop_lantern": {"name": "brass lantern"}},
        "variants": {"state_mara_keeper": {"owner": "cast_mara", "kind": "wardrobe_state", "name": "keeper's coat"},
                     "state_mara_soaked": {"owner": "cast_mara", "kind": "condition", "name": "soaked"},
                     "state_ned_oilskin": {"owner": "cast_ned", "kind": "wardrobe_state", "name": "oilskin"},
                     "age_mara_young": {"owner": "cast_mara", "kind": "age"}},
        "events": [
            {"cid": "chr_0001", "seq": 1, "line": "Mara waits", "cast_ids": ["cast_mara"], "location_id": "loc_harbor",
             "prop_ids": ["prop_lantern"], "participants": ["cast_mara", "state_mara_soaked"]},
            {"cid": "chr_0002", "seq": 2, "line": "Mara and Ned", "cast_ids": ["cast_mara", "cast_ned"],
             "location_id": "loc_harbor"},
            {"cid": "chr_0003", "seq": 3, "line": "Ned on the cliff", "cast_ids": ["cast_ned"], "location_id": "loc_cliff"},
            {"cid": "chr_0004", "seq": 4, "line": "Mara alone", "cast_ids": ["cast_mara"], "location_id": "loc_harbor"},
        ],
    }), encoding="utf-8")
    if plates:
        for rel in ("cast/cast_mara", "cast/cast_ned", "cast/age_mara_young", "cast/state_mara_keeper", "cast/state_mara_soaked",
                    "cast/state_ned_oilskin", "locations/loc_harbor", "locations/loc_cliff", "props/prop_lantern"):
            _png(root / "references" / f"{rel}.png")
    if moodboard:
        _png(root / "references" / "style" / "moodboard.png")
    return root


class RecordingAdapter:
    """Stands in for the Higgsfield adapter: records each render and writes an image."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail

    def render_image(self, *, model, prompt, destination, job_key, references=(), extra_args=None, fallback=None,
                     fallback_args=None):
        self.calls.append({"model": model, "prompt": prompt, "destination": Path(destination), "job_key": job_key,
                           "references": [Path(r) for r in references], "args": list(extra_args or []),
                           "fallback": fallback, "fallback_args": list(fallback_args or [])})
        if self.fail:
            raise RuntimeError("cover_art test: provider refused")
        _png(Path(destination))
        return Path(destination)


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


# --- routing -----------------------------------------------------------------------------------

def test_a_cover_from_the_story_is_an_edit_of_the_lead_plates_with_the_style_reference(tmp_path):
    root = _project(tmp_path)
    job = cover_art.plan_cover(root)
    assert job.route == "edit" and job.model == GPT and job.fallback == NANO
    assert job.args[:2] == ["--variant", "flare"] and "2:3" in job.args
    # The leads by moments (Mara 3, Ned 2) as the story dresses them (an outfit before a condition laid on it,
    # never the identity base or an age plate), the place they are most in, the key prop.
    assert [_rel(root, p) for p in job.references] == [
        "references/cast/state_mara_keeper.png", "references/cast/state_ned_oilskin.png",
        "references/locations/loc_harbor.png", "references/props/prop_lantern.png"]
    assert "Mara (input image 1)" in job.prompt and "STYLE REFERENCE" in job.prompt
    assert job.prompt.startswith("live action") and '"Harbor Light"' in job.prompt


def test_a_lead_without_a_wardrobe_plate_is_described_never_shown_in_base_layers(tmp_path):
    root = _project(tmp_path)
    for name in ("state_ned_oilskin.png",):
        (root / "references" / "cast" / name).unlink()
    job = cover_art.plan_cover(root)
    names = [p.name for p in job.references]
    assert "cast_ned.png" not in names and "cast_mara.png" not in names and "age_mara_young.png" not in names
    assert names[0] == "state_mara_keeper.png" and "Also featuring Ned" in job.prompt


def test_a_cover_from_words_alone_is_a_soul_first_image_with_no_inputs(tmp_path):
    root = _project(tmp_path)
    job = cover_art.plan_cover(root, prompt="A lantern on black water", use_ingredients=False)
    assert job.route == "base" and job.model == SOUL2 and job.fallback == Z_IMAGE
    assert job.references == [] and "2:3" in job.args
    assert "3:4" in job.fallback_args  # Z Image has no 2:3
    assert "A lantern on black water" in job.prompt and "STYLE REFERENCE" not in job.prompt


def test_an_edit_never_goes_without_the_style_reference(tmp_path):
    root = _project(tmp_path, moodboard=False)
    job = cover_art.plan_cover(root)
    assert job.route == "base" and job.references == [] and not job.style_reference


def test_a_story_cover_through_the_real_adapter_sends_the_style_reference_last_and_is_on_the_ledger(tmp_path, monkeypatch):
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

    root = _project(tmp_path)
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", "1")
    LocalMediaLedger(root).bind_handoff("chr-handoff")
    result = tmp_path / "provider.png"
    _png(result)
    created: list[list[str]] = []
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"

    def run(_binary, args, timeout=20):
        if args == ["version"]:
            return subprocess.CompletedProcess(args, 0, "higgsfield 1.1.26\n", "")
        if args[:2] == ["generate", "cost"]:
            return subprocess.CompletedProcess(args, 0, json.dumps({"credits": 0.2}), "")
        created.append(args)
        return subprocess.CompletedProcess(args, 0, json.dumps([{"id": "job", "result_url": result.as_uri()}]), "")

    adapter._run = run
    made = cover_art.render_cover(root, adapter, prompt="Mara raises the lantern")

    assert len(created) == 1
    args = created[0]
    assert args[:3] == ["generate", "create", "gpt_image_2_5"] and "flare" in args and "2:3" in args
    inputs = [args[i + 1] for i, a in enumerate(args) if a == "--image-references"]
    assert Path(inputs[-1]).as_posix().endswith("references/style/moodboard.png")
    assert [Path(p).name for p in inputs[:-1]] == ["state_mara_keeper.png", "state_ned_oilskin.png", "loc_harbor.png",
                                                   "prop_lantern.png"]
    item = LocalMediaLedger(root).get("cover:project_cover.png")
    assert item["status"] == "completed" and item["metadata"]["model"] == "gpt_image_2_5"
    assert item["artifact"].startswith("covers/cover_")
    receipt = cover_art.cover_receipt(root)
    assert receipt["source"] == "prompted" and receipt["model"] == "gpt_image_2_5" and receipt["route"] == "edit"
    assert receipt["references"][-1] == "references/style/moodboard.png"
    assert made["file"] == item["artifact"] and (root / "project_cover.png").is_file()


def test_a_cover_can_render_from_the_brief_before_the_story_is_handed_to_the_directors(tmp_path, monkeypatch):
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

    root = _project(tmp_path, plates=False, moodboard=False)
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", "1")
    result = tmp_path / "provider.png"
    _png(result)
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"
    adapter._run = lambda _b, args, timeout=20: subprocess.CompletedProcess(
        args, 0, "higgsfield 1.1.26\n" if args == ["version"] else json.dumps(
            {"credits": 0.1} if args[:2] == ["generate", "cost"] else [{"id": "j", "result_url": result.as_uri()}]), "")
    cover_art.render_cover(root, adapter, use_ingredients=False)
    assert LocalMediaLedger(root).handoff_kind() == "style_brief"
    assert cover_art.cover_receipt(root)["model"] == "text2image_soul_v2"


# --- the creator's cover ------------------------------------------------------------------------

def test_an_uploaded_cover_is_kept_in_history_and_never_replaced_by_the_pipeline(tmp_path):
    root = _project(tmp_path)
    _png(root / "references" / "dropbox" / "mine.png")
    assert cover_art.choose_cover(root, "references/dropbox/mine.png") == {"cover": "project_cover.png", "source": "upload"}
    before = revisions.file_digest(root / "project_cover.png")
    adapter = RecordingAdapter()

    assert cover_art.ensure_cover(root, adapter)["status"] == "kept"
    assert adapter.calls == [] and revisions.file_digest(root / "project_cover.png") == before
    state = cover_art.cover_state(root)
    assert state["source"] == "upload" and state["history"][0].startswith("covers/upload_")


def test_picking_an_earlier_cover_again_keeps_how_it_was_made(tmp_path):
    root = _project(tmp_path)
    adapter = RecordingAdapter()
    first = cover_art.render_cover(root, adapter, prompt="first", source="prompted")["file"]
    cover_art.render_cover(root, adapter, prompt="second", source="prompted")
    assert cover_art.cover_receipt(root)["prompt"] == "second"
    assert cover_art.choose_cover(root, first)["source"] == "prompted"
    receipt = cover_art.cover_receipt(root)
    assert receipt["prompt"] == "first" and receipt["file"] == first
    assert revisions.file_digest(root / "project_cover.png") != "missing"


def test_old_local_title_cards_are_not_covers(tmp_path):
    root = _project(tmp_path)
    _png(root / "reports" / "project_cover.png")
    (root / "reports" / "project_cover_meta.json").write_text(json.dumps(
        {"generationStatus": "generated", "model": "chatgpt_image_2_5_flare"}), encoding="utf-8")
    assert cover_art.current_cover(root) is None
    (root / "reports" / "project_cover_meta.json").write_text(json.dumps(
        {"generationStatus": "generated", "model": "google/nano-banana-pro"}), encoding="utf-8")
    assert cover_art.current_cover(root) == root / "reports" / "project_cover.png"


def test_choose_cover_only_takes_images_inside_the_project(tmp_path):
    root = _project(tmp_path)
    with pytest.raises(ValueError):
        cover_art.choose_cover(root, "../elsewhere.png")
    with pytest.raises(ValueError):
        cover_art.choose_cover(root, "story_context.json")


# --- the cover before the first boards and clips -------------------------------------------------

def _runner(root: Path, monkeypatch, adapter: RecordingAdapter, calls: list) -> LocalPipelineRunner:
    from pipeline.directing import director_boards
    from pipeline.media import higgsfield_cli_adapter

    def fake(name):
        def run(project_dir, context, given, *, redo=(), progress=None):
            calls.append(("cover" if (project_dir / "project_cover.png").is_file() else "no cover", name))
            assert given is adapter
            return {"made": [f"{name}_01"], "kept": [], "failed": []}
        return run

    monkeypatch.setattr(director_boards, "render_boards", fake("boards"))
    monkeypatch.setattr(director_boards, "render_clips", fake("clips"))
    monkeypatch.setattr(higgsfield_cli_adapter, "HiggsfieldCLIAdapter", lambda: adapter)
    runner = LocalPipelineRunner(root, media_authorized=True)
    runner.run_stage_scenes()
    runner.run_stage_shots()
    return runner


@pytest.mark.asyncio
async def test_the_first_director_boards_make_the_cover_first_from_the_story(tmp_path, monkeypatch):
    root = _project(tmp_path)
    adapter, calls = RecordingAdapter(), []
    runner = _runner(root, monkeypatch, adapter, calls)

    frames = await runner.run_render_frames()
    assert calls == [("cover", "boards")]
    assert frames["cover"]["status"] == "made" and frames["cover"]["source"] == "auto"
    (render,) = adapter.calls
    assert render["model"] == GPT and render["job_key"] == "cover:project_cover.png"
    assert [p.name for p in render["references"]] == ["state_mara_keeper.png", "state_ned_oilskin.png", "loc_harbor.png",
                                                       "prop_lantern.png"]
    assert cover_art.cover_receipt(root)["source"] == "auto"

    # Once there is a cover, later boards and clips never touch it.
    video = await runner.run_render_video()
    assert video["cover"]["status"] == "kept" and len(adapter.calls) == 1


@pytest.mark.asyncio
async def test_the_first_clips_make_the_cover_when_boards_came_without_one(tmp_path, monkeypatch):
    root = _project(tmp_path)
    adapter, calls = RecordingAdapter(), []
    runner = _runner(root, monkeypatch, adapter, calls)
    video = await runner.run_render_video()
    assert calls == [("cover", "clips")] and video["cover"]["status"] == "made"


@pytest.mark.asyncio
async def test_a_cover_the_creator_uploaded_is_never_replaced_before_boards(tmp_path, monkeypatch):
    root = _project(tmp_path)
    _png(root / "references" / "dropbox" / "mine.png")
    cover_art.choose_cover(root, "references/dropbox/mine.png")
    before = revisions.file_digest(root / "project_cover.png")
    adapter, calls = RecordingAdapter(), []
    frames = await _runner(root, monkeypatch, adapter, calls).run_render_frames()
    assert frames["cover"]["status"] == "kept" and adapter.calls == []
    assert revisions.file_digest(root / "project_cover.png") == before


@pytest.mark.asyncio
async def test_a_failed_cover_never_stops_the_boards(tmp_path, monkeypatch):
    root = _project(tmp_path)
    adapter, calls = RecordingAdapter(fail=True), []
    frames = await _runner(root, monkeypatch, adapter, calls).run_render_frames()
    assert calls == [("no cover", "boards")] and frames["made"] == ["boards_01"]
    assert frames["cover"]["status"] == "failed" and "provider refused" in frames["cover"]["error"]
    assert cover_art.current_cover(root) is None


@pytest.mark.asyncio
async def test_without_the_moodboard_and_plates_the_cover_waits(tmp_path, monkeypatch):
    root = _project(tmp_path, plates=False, moodboard=False)
    adapter, calls = RecordingAdapter(), []
    frames = await _runner(root, monkeypatch, adapter, calls).run_render_frames()
    assert frames["cover"]["status"] == "skipped" and adapter.calls == []


# --- the cover stage ------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_the_cover_stage_renders_the_saved_request_once_approved(tmp_path, monkeypatch):
    from pipeline.media import higgsfield_cli_adapter

    root = _project(tmp_path)
    with pytest.raises(LocalRunnerError, match="No provider job was submitted"):
        await LocalPipelineRunner(root).run_cover()

    saved = cover_art.save_request(root, prompt="  Mara at the harbor wall,  dusk ", use_ingredients=False)
    assert saved["plan"]["route"] == "base" and saved["plan"]["modelName"] == "Soul 2.0"
    adapter = RecordingAdapter()
    monkeypatch.setattr(higgsfield_cli_adapter, "HiggsfieldCLIAdapter", lambda: adapter)
    done = await LocalPipelineRunner(root, media_authorized=True).run_cover()

    assert done["stage"] == "cover" and done["route"] == "base" and adapter.calls[0]["model"] == SOUL2
    assert "Mara at the harbor wall, dusk" in adapter.calls[0]["prompt"]
    assert not (root / "covers" / "request.json").exists()
    state = cover_art.cover_state(root)
    assert state["source"] == "prompted" and state["prompt"] == "Mara at the harbor wall, dusk"


def test_cover_state_reads_what_a_render_would_use(tmp_path):
    from pipeline.directing.story_context import load_story_context

    root = _project(tmp_path)
    state = cover_art.cover_state(root, load_story_context(root))
    assert state["path"] is None and state["source"] is None and state["styleReference"] is True
    assert [i["id"] for i in state["available"]] == ["cast_mara", "cast_ned", "loc_harbor", "prop_lantern"]
    assert cover_art.cover_ingredients(root, load_story_context(root))[0]["path"] == "references/cast/state_mara_keeper.png"
