from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.directing import director_boards as db
from pipeline.directing.director_runtime import LocalDirector, doctrine, validate_decision
from pipeline.directing import media_revision
from pipeline.media.moodboard import render_moodboard
from tests.support.director_runtime import answer, director
from tests.test_director_boards import _event, _plates, _png, _project


class Media:
    def __init__(self):
        self.images = []
        self.clips = []

    def model_capabilities(self, model):
        return {"model": model, "max_image_references": 14}

    def render_image(self, **kwargs):
        self.images.append(kwargs)
        _png(kwargs["destination"])
        return kwargs["destination"]

    def render_video(self, **kwargs):
        self.clips.append(kwargs)
        kwargs["destination"].parent.mkdir(parents=True, exist_ok=True)
        kwargs["destination"].write_bytes(str(kwargs.get("job_key")).encode() * 2_000)  # each job its own bytes
        return kwargs["destination"]


def project(root: Path, *, seconds=8, events=None, nodes=None):
    events = events or [_event(1, "loc_market"), _event(2, "loc_market")]
    ctx = _project(root, seconds=seconds, events=events, nodes=nodes or {})
    _plates(root, "cast/cast_runner.png", "locations/loc_market.png", "locations/loc_market_tour.png", "style/moodboard.png")
    return ctx


def render(root, ctx, media):
    assert not db.render_boards(root, ctx, media, director=director(root))["failed"]


def test_story_edit_preserves_old_spec_and_image_until_explicit_redo(tmp_path):
    ctx, media = project(tmp_path), Media()
    render(tmp_path, ctx, media)
    image, spec = tmp_path / "frames/director_boards/board_01.png", tmp_path / "frames/director_boards/board_01.json"
    original = image.read_bytes(), spec.read_bytes()
    ctx.events[0]["line"] = "The Runner reverses direction."
    result = db.render_boards(tmp_path, ctx, media, director=director(tmp_path))
    assert result["failed"] and not result["kept"]
    assert (image.read_bytes(), spec.read_bytes()) == original
    assert len(media.images) == 1
    assert db.render_boards(tmp_path, ctx, media, director=director(tmp_path), redo=["board_01"])["made"] == ["board_01"]
    assert json.loads(spec.read_text())["shots"][0]["action"] == "The Runner reverses direction"


def test_same_inputs_skip_and_reference_replacement_invalidates(tmp_path):
    ctx, media = project(tmp_path), Media()
    render(tmp_path, ctx, media)
    assert db.render_boards(tmp_path, ctx, media)["kept"] == ["board_01"]
    _png(tmp_path / "references/cast/cast_runner.png")
    assert db.render_boards(tmp_path, ctx, media)["failed"]
    assert len(media.images) == 1


def test_clip_uses_accepted_board_and_detects_rerendered_board(tmp_path):
    ctx, media = project(tmp_path), Media()
    render(tmp_path, ctx, media)
    assert db.render_clips(tmp_path, ctx, media, director=director(tmp_path))["made"] == ["board_01"]
    assert db.render_clips(tmp_path, ctx, media)["kept"] == ["board_01"]
    assert len(db.current_clips(tmp_path, ctx)) == 1
    render_prompt = media.images[0]["prompt"]
    assert "restrained profile composition" in render_prompt
    assert "motivated lateral track" in media.clips[0]["prompt"]
    db.render_boards(tmp_path, ctx, media, director=director(tmp_path), redo=["board_01"])
    assert db.render_clips(tmp_path, ctx, media)["failed"]
    with pytest.raises(ValueError, match="missing or stale"):
        db.current_clips(tmp_path, ctx)


def test_legacy_media_cannot_be_claimed_current_without_a_receipt(tmp_path):
    ctx, media = project(tmp_path), Media()
    _png(tmp_path / "frames/director_boards/board_01.png")
    assert db.render_boards(tmp_path, ctx, media)["failed"]
    assert not media.images
    assert not (tmp_path / "frames/director_boards/board_01.json").exists()


def test_oversized_moment_is_rejected_without_truncation(tmp_path):
    ctx = project(tmp_path, seconds=60, events=[_event(1, "loc_market")])
    with pytest.raises(ValueError, match="Split its action"):
        db.plan_boards(tmp_path, ctx)


@pytest.mark.parametrize("duration", [2, 3.5, 31, 60])
def test_clip_duration_never_pads_or_truncates(tmp_path, duration):
    ctx = project(tmp_path, seconds=8)
    board = db.plan_boards(tmp_path, ctx)[0]
    board.duration = duration
    with pytest.raises(ValueError, match="whole number"):
        db.clip_seconds(board)


def test_every_costume_state_is_attached_to_the_board_request(tmp_path):
    nodes = {"state_red": {"cast_id": "cast_runner", "name": "red coat", "applies": ["chr_0001"]},
             "state_blue": {"cast_id": "cast_runner", "name": "blue coat", "applies": ["chr_0002"]}}
    ctx, media = project(tmp_path, nodes=nodes), Media()
    _plates(tmp_path, "cast/state_red.png", "cast/state_blue.png")
    render(tmp_path, ctx, media)
    board = db.plan_boards(tmp_path, ctx)[0]
    assert [Path(p) for p in media.images[0]["references"]] == [tmp_path / r for r in board.references]
    supplied = {Path(p).name for p in db.ingredient_plates(board)}
    assert {"state_red.png", "state_blue.png", "loc_market.png", "loc_market_tour.png", "moodboard.png"} <= supplied
    data = json.loads((tmp_path / "frames/director_boards/board_01.json").read_text())
    assert {s["continuity"] for s in data["shots"]} == {"The Runner: red coat", "The Runner: blue coat"}


def test_missing_costume_blocks_media_instead_of_using_the_wrong_base(tmp_path):
    ctx = project(tmp_path, nodes={"state_wet": {"cast_id": "cast_runner", "applies": ["chr_0001"]}})
    media = Media()
    result = db.render_boards(tmp_path, ctx, media, director=director(tmp_path))
    assert "state_wet.png" in result["failed"][0]["error"]
    assert not media.images


def test_dialogue_and_cut_coverage_are_complete_and_ordered(tmp_path):
    speech = [{"cid": f"dlg_{n}", "speaker_name": "The Runner", "text": f"Line {n}."} for n in range(9)]
    ctx = project(tmp_path, seconds=8, events=[_event(1, "loc_market", dialogue=speech), _event(2, "loc_market")])
    board = db.plan_boards(tmp_path, ctx)[0]
    assert [d["line"] for s in board.shots for d in s.dialogue] == [f"Line {n}." for n in range(9)]
    assert db.validate_coverage(tmp_path, ctx, [board])["cut_moments"] == ["chr_0001", "chr_0002"]
    board.shots[0].dialogue.pop()
    with pytest.raises(ValueError, match="Dialogue coverage"):
        db.validate_coverage(tmp_path, ctx, [board])


def test_reference_budget_is_never_satisfied_by_dropping_ingredients(tmp_path):
    ctx = project(tmp_path)
    ctx.cast = {f"cast_{i}": {"name": f"Actor {i}"} for i in range(14)}
    ctx.events[0]["cast_ids"] = list(ctx.cast)
    with pytest.raises(ValueError, match="reference budget"):
        db.plan_boards(tmp_path, ctx)


def test_invalid_saved_cut_cannot_silently_expand_or_omit_moments(tmp_path):
    ctx = project(tmp_path)
    path = tmp_path / "story/cut.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"moments": ["chr_0001", "chr_missing"]}))
    with pytest.raises(ValueError, match="removed moments"):
        db.plan_boards(tmp_path, ctx)


def test_assembly_rejects_missing_clip_and_ignores_obsolete_extras(tmp_path):
    ctx, media = project(tmp_path, seconds=8, events=[_event(1, "loc_market"), _event(2, "loc_alley")]), Media()
    _plates(tmp_path, "locations/loc_alley.png")
    render(tmp_path, ctx, media)
    db.render_clips(tmp_path, ctx, media, director=director(tmp_path))
    stale = tmp_path / "video/clips/clip_99.mp4"
    stale.write_bytes(b"obsolete")
    assert [p.name for p in db.current_clips(tmp_path, ctx)] == ["clip_01.mp4", "clip_02.mp4"]
    (tmp_path / "video/clips/clip_02.mp4").unlink()
    with pytest.raises(ValueError, match="board_02"):
        db.current_clips(tmp_path, ctx)


def test_full_prompt_and_emit_validation_control_real_renderer_fields(tmp_path):
    ctx = project(tmp_path)
    board = db.plan_boards(tmp_path, ctx)[0]
    task = db.frame_task(tmp_path, ctx, board, board.shots[0], db.board_revision(tmp_path, ctx, board))
    seen = []

    def call(**kwargs):
        seen.append(kwargs["prompt"])
        return answer(**kwargs)

    runtime = LocalDirector(tmp_path, call=call)
    result = runtime.decide("image_director", task)
    assert result["shot"]["angle"] == "eye-level profile"
    assert doctrine("image_director") in seen[0]
    assert "Frame director renderer prompt authority" in seen[0]
    runtime.decide("image_director", task)
    assert len(seen) == 1
    envelope = answer(prompt="PINNED TASK:\n" + json.dumps(task), images=[], request_id="fixture")
    envelope["result"]["shot"]["action"] = "Invent a different event."
    with pytest.raises(ValueError, match="authored action"):
        validate_decision("image_director", envelope, task)


def test_a_refused_decision_is_asked_once_more_with_the_reason(tmp_path):
    ctx = project(tmp_path)
    board = db.plan_boards(tmp_path, ctx)[0]
    task = db.frame_task(tmp_path, ctx, board, board.shots[0], db.board_revision(tmp_path, ctx, board))
    prompts = []

    def call(**kwargs):
        prompts.append(kwargs["prompt"])
        envelope = answer(**kwargs)
        if len(prompts) == 1:  # the first answer renames the cell it was asked to direct
            envelope["result"]["frame_id"] = "board_01_S09"
        return envelope

    result = LocalDirector(tmp_path, call=call).decide("image_director", task)
    assert result["frame_id"] == task["locked"]["frame_id"] and len(prompts) == 2
    assert "REFUSED: Director changed locked frame_id." in prompts[1]

    def stubborn(**kwargs):
        envelope = answer(**kwargs)
        envelope["result"]["frame_id"] = "board_01_S09"
        return envelope

    other = db.frame_task(tmp_path, ctx, board, board.shots[1], db.board_revision(tmp_path, ctx, board))
    with pytest.raises(ValueError, match="locked frame_id"):
        LocalDirector(tmp_path, call=stubborn).decide("image_director", other)


@pytest.mark.parametrize("change", ["frame_id", "context_manifest_id", "decision_id"])
def test_director_cannot_change_locked_identities(tmp_path, change):
    ctx = project(tmp_path)
    board = db.plan_boards(tmp_path, ctx)[0]
    task = db.frame_task(tmp_path, ctx, board, board.shots[0], db.board_revision(tmp_path, ctx, board))
    envelope = answer(prompt="PINNED TASK:\n" + json.dumps(task), images=[], request_id="fixture")
    envelope["result"][change] = "other"
    with pytest.raises(ValueError, match="locked"):
        validate_decision("image_director", envelope, task)


def test_locked_bookkeeping_is_the_programs_and_a_stale_context_still_fails(tmp_path):
    ctx = project(tmp_path)
    board = db.plan_boards(tmp_path, ctx)[0]
    task = db.frame_task(tmp_path, ctx, board, board.shots[0], db.board_revision(tmp_path, ctx, board))
    envelope = answer(prompt="PINNED TASK:\n" + json.dumps(task), images=[], request_id="fixture")
    # A model that mistypes one of eight 64-character hashes, or lists what it looked at, is not answering
    # another task: the program restores what it owns.
    envelope["result"]["revision"]["story_revision"] = task["locked"]["revision"]["story_revision"][:40]
    envelope["result"]["observed_artifact_ids"] = ["artifact_cast_sheet"]
    result = validate_decision("image_director", envelope, task)
    assert result["revision"] == task["locked"]["revision"] and result["observed_artifact_ids"] == []
    envelope["context_id"] = "context_other"
    with pytest.raises(ValueError, match="stale context"):
        validate_decision("image_director", envelope, task)


def test_uploaded_style_is_described_before_soul_samples_and_retry_reuses_samples(tmp_path):
    _plates(tmp_path, "dropbox/style.png")
    style_calls = []

    class Style:
        def describe_style(self, images):
            style_calls.append(images)
            return "Flat cel shading, fine ink outlines, muted indigo and warm cream palette."

    media = Media()
    result = render_moodboard(tmp_path, media, style="anime_clean", look="", premise="A courier", director=Style())
    assert result["samples"] == 6 and result["creator_references"] == 1
    assert style_calls == [["references/dropbox/style.png"]]
    assert all("fine ink outlines" in call["prompt"] for call in media.images)
    assert render_moodboard(tmp_path, media, style="anime_clean", look="", premise="A courier", director=Style())["kept"]
    assert len(media.images) == 6
    # Six independent text-only Soul 2 samples of six different scenes; never the story, never an edit.
    assert {call["model"] for call in media.images} == {"text2image_soul_v2"}
    assert len({call["prompt"] for call in media.images}) == 6
    assert not any(call.get("references") for call in media.images)
    assert all("A courier" not in call["prompt"] for call in media.images)


def test_style_description_rejects_an_omitted_uploaded_image(tmp_path):
    _plates(tmp_path, "dropbox/style.png")
    runtime = LocalDirector(tmp_path, call=lambda **kwargs: {"style_description": "Detailed style with warm light and grain.",
                                                            "source_images": []})
    with pytest.raises(ValueError, match="every supplied image"):
        runtime.describe_style(["references/dropbox/style.png"])


def test_path_escape_cannot_become_a_media_reference(tmp_path):
    with pytest.raises(ValueError, match="escapes"):
        media_revision.project_path(tmp_path, "../outside.png")


def test_finished_provider_output_recovers_after_local_crop_failure_without_respending(tmp_path, monkeypatch):
    ctx, media = project(tmp_path), Media()
    crop = db.cut_cells
    monkeypatch.setattr(db, "cut_cells", lambda *args: (_ for _ in ()).throw(RuntimeError("interrupted crop")))
    assert db.render_boards(tmp_path, ctx, media, director=director(tmp_path))["failed"]
    assert len(media.images) == 1
    monkeypatch.setattr(db, "cut_cells", crop)
    assert db.render_boards(tmp_path, ctx, media)["kept"] == ["board_01"]
    assert len(media.images) == 1
    assert db.accepted_board(tmp_path, ctx, db.plan_boards(tmp_path, ctx)[0]) is not None


def test_edit_during_direction_stops_before_paid_submission(tmp_path):
    ctx, media = project(tmp_path), Media()
    saved = tmp_path / "story_context.json"
    saved.write_text(json.dumps(ctx.to_dict()))

    def call(**kwargs):
        changed = ctx.to_dict()
        changed["events"][0]["line"] = "A different story now."
        saved.write_text(json.dumps(changed))
        return answer(**kwargs)

    result = db.render_boards(tmp_path, ctx, media, director=LocalDirector(tmp_path, call=call))
    assert "inputs changed" in result["failed"][0]["error"]
    assert not media.images


def test_moodboard_retry_keeps_the_successful_samples(tmp_path):
    class Interrupted(Media):
        def render_image(self, **kwargs):
            if len(self.images) == 2:
                raise RuntimeError("interrupted sample")
            return super().render_image(**kwargs)

    first = Interrupted()
    (tmp_path / "project.json").write_text("{}")
    with pytest.raises(RuntimeError, match="interrupted sample"):
        render_moodboard(tmp_path, first, style="live_clear", look="", premise="A courier")
    retry = Media()
    result = render_moodboard(tmp_path, retry, style="live_clear", look="", premise="A courier")
    assert result["samples"] == 6
    assert len(retry.images) == 4


def test_cached_dialogue_id_resolves_delivery_and_keeps_narration_off_screen(tmp_path):
    nodes = {"dlg_narrator": {"speaker": "cast_runner", "delivery": "quiet narration", "on_screen": False}}
    ctx = project(tmp_path, events=[_event(1, "loc_market", dialogue=[{
        "id": "dlg_narrator", "speaker_name": "The Runner", "text": "The canal remembers."}])], nodes=nodes)
    line = db.plan_boards(tmp_path, ctx)[0].shots[0].dialogue[0]
    assert line["cid"] == "dlg_narrator"
    assert line["voice"] == "quiet narration" and line["on_screen"] == "no"


def test_a_reply_with_a_draft_and_its_correction_reads_as_the_correction():
    from pipeline.directing.director_runtime import json_objects

    draft = {"context_id": "c1", "status": "ready", "result": {"observed_artifact_ids": ["x"]}}
    fixed = {"context_id": "c1", "status": "ready", "result": {"observed_artifact_ids": []}, "decision_summary": "Hold."}
    raw = json.dumps(draft) + "\nCorrected:\n```json\n" + json.dumps(fixed) + '\n```\n{"note": "done"}'
    found = json_objects(raw)
    assert len(found) == 3
    assert max(enumerate(found), key=lambda item: (len(item[1]), item[0]))[1] == fixed
    assert json_objects('say {"a": "a { brace"} then {broken') == [{"a": "a { brace"}]


def test_a_note_saved_with_a_bom_still_reaches_the_board(tmp_path):
    notes = tmp_path / "story" / "director_notes.json"
    notes.parent.mkdir(parents=True)
    notes.write_bytes(b"\xef\xbb\xbf" + json.dumps({"frames": {"board_01": "One lantern only."}}).encode("utf-8"))
    assert db.production_note(tmp_path, "frames", "board_01") == "One lantern only."
