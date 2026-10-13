"""A references run remakes what a note changed and what is made from a remade plate; a busy project is reported as busy."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

from core.file_lock import advisory_path_lock
from pipeline.directing import media_revision as revisions
from pipeline.media.reference_plates import _plate_inputs, _plate_revision, complete_redo, moodboard, plan_plates
from tests.test_director_boards import _event, _plates, _project


def _rendered(root: Path, ctx) -> list:
    """Every plate on disk with a current receipt, as a finished references run leaves them."""
    plates = plan_plates(root, ctx)
    for item in plates:
        item.path.parent.mkdir(parents=True, exist_ok=True)
        Image.frombytes("RGB", (96, 96), os.urandom(96 * 96 * 3)).save(item.path)  # past the 10 KB plate floor
        prompt, references = _plate_inputs(item, moodboard(root))
        revisions.checkpoint(item.path, _plate_revision(root, item, prompt, references=references))
    return plates


def _world(root: Path):
    ctx = _project(root, seconds=6, events=[_event(1, "loc_market")], nodes={})
    ctx.locations = {"loc_market": {"cid": "loc_market", "name": "the market", "description": "a paved aisle",
                                    "radial": {"000": "the mouth"}}}
    return ctx


def test_a_note_puts_its_plate_and_everything_made_from_it_in_the_run(tmp_path):
    ctx = _world(tmp_path)
    _rendered(tmp_path, ctx)
    assert complete_redo(tmp_path, plan_plates(tmp_path, ctx), [])["added"] == {}

    (tmp_path / "references" / "notes.json").write_text(json.dumps({"loc_market": "at night, in rain"}))
    plan = complete_redo(tmp_path, plan_plates(tmp_path, ctx), ["cast_runner"])
    assert plan["added"] == {"loc_market": "your note changed it", "loc_market_tour": "made from the market"}
    assert plan["redo"] == ["cast_runner", "loc_market", "loc_market_tour"]


def test_remaking_a_base_brings_what_is_edited_from_it(tmp_path):
    ctx = _world(tmp_path)
    plates = _rendered(tmp_path, ctx)
    plan = complete_redo(tmp_path, plates, ["cast_runner", "loc_market"])
    assert plan["redo"] == ["cast_runner", "loc_market", "loc_market_tour"]  # the tour shares the place's id
    assert complete_redo(tmp_path, plates, ["all"]) == {"redo": ["all"], "added": {}}


def test_the_approval_card_says_what_else_the_run_remakes(tmp_path, monkeypatch):
    from pipeline.llm import director_chat

    ctx = _world(tmp_path)
    _rendered(tmp_path, ctx)
    (tmp_path / "references" / "notes.json").write_text(json.dumps({"loc_market": "at night"}))
    monkeypatch.setattr("pipeline.directing.story_context.load_story_context", lambda root: ctx)
    out = director_chat.complete_reference_redo(tmp_path, {"summary": "Fix the courier.", "redo": ["cast_runner"]})
    assert out["redo"] == ["cast_runner", "loc_market", "loc_market_tour"]
    assert out["summary"].startswith("Fix the courier. Also remaking: loc_market (your note changed it)")


def test_a_run_on_a_busy_project_says_so_and_starts_nothing(tmp_path):
    (tmp_path / "project.json").write_text("{}")
    with advisory_path_lock(tmp_path / "local_pipeline", timeout_seconds=0):
        done = subprocess.run([sys.executable, "-m", "cli.morpheus_cli", "run", str(tmp_path), "--stage", "references",
                               "--json"], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1])
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert done.returncode == 3 and result["busy"] is True and "Another run is already working" in result["error"]
