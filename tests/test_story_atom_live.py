import json
import sqlite3
from pathlib import Path

from core.local_project import LocalProject
from pipeline.studio_view import studio_view


def _sandbox(root: Path, nodes: dict, *, status: str = "running", finished: tuple[str, ...] = ()) -> None:
    sandbox = root / "story_atom" / "proj_live"
    sandbox.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(sandbox / "store.db")
    con.execute("create table if not exists nodes (cid text, fields text, is_current int)")
    con.execute("delete from nodes")
    con.executemany("insert into nodes values (?, ?, 1)", [(cid, json.dumps(f)) for cid, f in nodes.items()])
    con.commit()
    con.close()
    (sandbox / "status.json").write_text(json.dumps({"status": status, "waves": ["1", "2", "3"]}), encoding="utf-8")
    for agent in finished:
        wave, name = agent.split("/")
        out = sandbox / "agents" / f"wave_{wave}" / name
        out.mkdir(parents=True, exist_ok=True)
        (out / "main.output.json").write_text("{}", encoding="utf-8")


def test_the_studio_shows_the_story_as_each_part_lands(tmp_path: Path) -> None:
    LocalProject.initialize(target_dir=tmp_path / "p", name="Rooftop", scope="short_story", media_style="claymation",
                            raw_prompt="A robot waters a flower.")
    root = tmp_path / "p"

    # Waves 1 and 2 have landed: people, places and props show; moments not yet.
    _sandbox(root, {"cast_robot": {"name": "Robot Gardener", "description": "a tiny clay robot"},
                    "loc_roof": {"name": "the rooftop"}, "prop_flower": {"name": "the glowing flower"}},
             finished=("1/synopsis_agent", "2/cast_agent", "2/location_agent", "2/prop_agent"))
    view = studio_view(root)
    assert [c["name"] for c in view["cast"]] == ["Robot Gardener"]
    assert [p["name"] for p in view["props"]] == ["the glowing flower"] and view["moments"] == []
    progress = view["storyProgress"]
    assert progress["running"] and [w["wave"] for w in progress["waves"]] == ["1", "2", "3"]
    wave2 = {a["id"]: a["done"] for a in progress["waves"][1]["agents"]}
    assert wave2 == {"cast_agent": True, "location_agent": True, "prop_agent": True}
    assert not any(a["done"] for a in progress["waves"][2]["agents"])

    # Wave 3 writes the moments: they appear on the next read.
    _sandbox(root, {"cast_robot": {"name": "Robot Gardener"}, "loc_roof": {"name": "the rooftop"},
                    "chr_0001": {"line": "cast_robot waters the flower", "participants": ["cast_robot", "loc_roof"]}},
             finished=("3/chrono_agent",))
    moments = studio_view(root)["moments"]
    assert [m["line"] for m in moments] == ["Robot Gardener waters the flower"]
    assert moments[0]["castIds"] == ["cast_robot"]
