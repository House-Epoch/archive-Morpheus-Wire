from pathlib import Path

from pipeline.storyatom.production_state import (
    clear_image_artifact,
    get_artifact,
    load_production_state,
    save_production_state,
    stamp_artifact,
)


def test_clear_image_artifact_drops_occupancy_and_keeps_the_row() -> None:
    state: dict = {}
    stamp_artifact(
        state,
        "state_zhao_booth",
        image_artifact_id="cast/variants/zhao.png",
        status="user_uploaded",
        modified_by="ui_upload",
        kind="cast_state",
    )
    cleared = clear_image_artifact(state, "state_zhao_booth")
    assert cleared["status"] == "pending"
    assert not str(cleared.get("image_artifact_id") or "").strip()
    assert not str(cleared.get("modified_by") or "").strip()
    assert "state_zhao_booth" in state["artifacts"]


def test_clear_image_artifact_survives_production_save(tmp_path: Path) -> None:
    state: dict = {}
    stamp_artifact(
        state,
        "state_zhao_booth",
        image_artifact_id="cast/variants/zhao.png",
        status="complete",
        storage_object_path="proj/cast/variants/zhao.png",
        storage_bucket="project-assets",
        kind="cast_state",
    )
    save_production_state(tmp_path, state)
    live = load_production_state(tmp_path)
    clear_image_artifact(live, "state_zhao_booth")
    save_production_state(tmp_path, live)
    again = get_artifact(load_production_state(tmp_path), "state_zhao_booth")
    assert again["status"] == "pending"
    assert "image_artifact_id" in again
    assert not str(again.get("image_artifact_id") or "").strip()
    assert not str(again.get("storage_object_path") or "").strip()
    assert "state_zhao_booth" in (load_production_state(tmp_path).get("artifacts") or {})
