"""A rejected or failed render moves on to the next model that can do the job."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from pipeline.local_media_state import LocalMediaLedger, LocalMediaStateError
from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter, recovery_attempts


def _adapter(tmp_path: Path, *, rejects: set[str], unpriced: set[str] = frozenset()) -> tuple[HiggsfieldCLIAdapter, list]:
    os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"
    (tmp_path / "project.json").write_text(json.dumps({"meta": {"conversation_context": {"agreed_duration_seconds": 15}}}),
                                           encoding="utf-8")
    LocalMediaLedger(tmp_path).bind_handoff("h1")
    result = tmp_path / "provider.png"
    result.write_bytes(b"image")
    created: list[tuple[str, list[str]]] = []
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"

    def run(_binary, args, timeout=20):
        if args == ["version"]:
            return subprocess.CompletedProcess(args, 0, "higgsfield 1.1.26\n", "")
        if args[:2] == ["generate", "cost"]:
            if args[2] in unpriced:
                return subprocess.CompletedProcess(args, 2, "", "aspect_ratio 21:9 is not supported")
            return subprocess.CompletedProcess(args, 0, json.dumps({"credits": 0.1}), "")
        created.append((args[2], args))
        if args[2] in rejects:
            return subprocess.CompletedProcess(args, 3, json.dumps([{"status": "nsfw", "error": "Content rejected"}]), "")
        return subprocess.CompletedProcess(args, 0, json.dumps([{"id": "job", "result_url": result.as_uri()}]), "")

    adapter._run = run
    return adapter, created


def test_a_rejected_plate_walks_down_the_chain_to_a_model_that_renders_it(tmp_path):
    adapter, created = _adapter(tmp_path, rejects={"soul_cinematic", "z_image"})
    out = adapter.render_image(model="soul_cinematic", prompt="a plate", destination=tmp_path / "loc.png",
                               job_key="ref:location:loc_a", extra_args=["--aspect_ratio", "16:9", "--quality", "2k"],
                               fallback="z_image", fallback_args=["--aspect_ratio", "16:9"])
    assert out.read_bytes() == b"image"
    assert [m for m, _ in created] == ["soul_cinematic", "z_image", "nano_banana_2_1"]
    assert created[-1][1][created[-1][1].index("--aspect_ratio") + 1] == "16:9"
    item = LocalMediaLedger(tmp_path).get("ref:location:loc_a")
    assert item["status"] == "completed" and item["metadata"]["model"] == "nano_banana_2_1"
    # Each rejection is on record with its model and the provider's reason.
    assert [h["metadata"]["model"] for h in item["history"]] == ["soul_cinematic", "z_image"]
    assert "nsfw: Content rejected" in item["history"][0]["error"]


def test_an_edit_only_falls_back_to_models_that_edit(tmp_path):
    adapter, created = _adapter(tmp_path, rejects={"gpt_image_2_5", "nano_banana_2_1"})
    base = tmp_path / "base.png"
    base.write_bytes(b"base")
    with pytest.raises(RuntimeError) as failed:
        adapter.render_image(model="gpt_image_2_5", prompt="change the outfit", destination=tmp_path / "state.png",
                             job_key="ref:cast:state_a", references=[base], extra_args=["--aspect_ratio", "3:4"],
                             fallback="nano_banana_2_1", fallback_args=["--aspect_ratio", "3:4"])
    assert [m for m, _ in created] == ["gpt_image_2_5", "nano_banana_2_1"]
    assert "could not be rendered by any model" in str(failed.value) and "Content rejected" in str(failed.value)


def test_a_model_that_will_not_price_the_job_is_skipped_without_spending(tmp_path):
    adapter, created = _adapter(tmp_path, rejects=set(), unpriced={"soul_cinematic"})
    adapter.render_image(model="soul_cinematic", prompt="a tour", destination=tmp_path / "tour.png",
                         job_key="ref:tour:loc_a", extra_args=["--aspect_ratio", "21:9"])
    assert [m for m, _ in created] == ["z_image"]


def test_a_local_failure_stops_at_once(tmp_path):
    adapter, created = _adapter(tmp_path, rejects=set())
    LocalMediaLedger(tmp_path).bind_handoff("")
    with pytest.raises(LocalMediaStateError):
        adapter.render_image(model="soul_cinematic", prompt="a plate", destination=tmp_path / "p.png",
                             job_key="ref:cast:cast_a", fallback="z_image")
    assert created == []


def test_the_chain_keeps_the_ratio_and_skips_models_already_tried():
    assert recovery_attempts(["soul_cinematic", "z_image"], ["--aspect_ratio", "3:4", "--quality", "2k"], editing=False) == [
        ("nano_banana_2_1", ["--aspect_ratio", "3:4"]), ("gpt_image_2_5", ["--aspect_ratio", "3:4", "--quality", "medium"])]
    assert recovery_attempts(["gpt_image_2_5"], [], editing=True) == [("nano_banana_2_1", [])]


def test_a_long_prompt_reaches_the_cli_through_a_json_file(tmp_path):
    seen: list[str] = []
    adapter, created = _adapter(tmp_path, rejects=set())
    inner = adapter._run

    def run(binary, args, timeout=20):
        value = args[args.index("--prompt") + 1] if "--prompt" in args else ""
        if value.startswith("@"):
            seen.append(json.loads(Path(value[1:]).read_text(encoding="utf-8")))
        return inner(binary, args, timeout)

    adapter._run = run
    board = "Director Board " * 3000  # past the Windows command-line limit
    adapter.render_image(model="gpt_image_2_5", prompt=board, destination=tmp_path / "board.png", job_key="board:board_01",
                         extra_args=["--aspect_ratio", "16:9"])
    assert seen == [board, board]  # the price check and the job both read the whole prompt from the file
    assert created[0][1][created[0][1].index("--prompt") + 1].startswith("@")
    assert not list(Path(seen and created[0][1][created[0][1].index("--prompt") + 1][1:]).parent.glob("morpheus_prompt_*"))
    adapter.render_image(model="gpt_image_2_5", prompt="short", destination=tmp_path / "p.png", job_key="ref:cast:a",
                         extra_args=["--aspect_ratio", "3:4"])
    assert created[-1][1][created[-1][1].index("--prompt") + 1] == "short"


def test_a_paid_render_that_failed_to_save_is_fetched_again_not_paid_twice(tmp_path):
    adapter, created = _adapter(tmp_path, rejects=set())
    real_persist = adapter._persist_result
    calls = {"n": 0}

    def flaky(url, destination):
        calls["n"] += 1
        if calls["n"] == 1:
            raise FileNotFoundError("the path was too long")
        return real_persist(url, destination)

    adapter._persist_result = flaky
    args = dict(model="gpt_image_2_5", prompt="board", destination=tmp_path / "board.png", job_key="board:board_01",
                extra_args=["--aspect_ratio", "16:9"])
    with pytest.raises(FileNotFoundError):
        adapter.render_image(**args)
    failed = LocalMediaLedger(tmp_path).get("board:board_01")
    assert failed["status"] == "failed" and failed["metadata"]["result_url"] and len(created) == 1

    assert adapter.render_image(**args).read_bytes() == b"image"
    assert len(created) == 1  # no second job
    item = LocalMediaLedger(tmp_path).get("board:board_01")
    assert item["status"] == "completed" and item["quote"] == 0.0 and item["metadata"]["model"] == "gpt_image_2_5"

    # A different prompt is a different job: it renders.
    adapter.render_image(**{**args, "prompt": "another board", "job_key": "board:board_02"})
    assert len(created) == 2
