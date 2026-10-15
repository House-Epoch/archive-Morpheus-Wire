import json
import sqlite3
from pathlib import Path

from pipeline import demo_project
from pipeline.demo_project import DEMO_ID, DEMO_NAME, ROOT_TOKEN, install, prepare

OLD_ID = "proj_0123456789ab"


def _project(root: Path) -> Path:
    src = root / "projects" / "old_name_abcd1234"
    (src / "story_atom" / OLD_ID).mkdir(parents=True)
    (src / "work" / "attempts").mkdir(parents=True)
    (src / "chat").mkdir()
    (src / "export").mkdir()
    (src / "project.json").write_text(json.dumps({
        "id": OLD_ID, "name": "Old Name", "slug": "old_name",
        "history": [{"output_path": str(src / "export" / "final_film.mp4")}],
    }), encoding="utf-8")
    (src / "export" / "final_film.mp4").write_bytes(b"\x00film")
    (src / "agent.md").write_text(f"You run inside `{src.as_posix()}`.", encoding="utf-8")
    (src / "work" / "attempts" / "a.json").write_text("{}", encoding="utf-8")
    (src / "chat" / "transcript.jsonl").write_text('{"role": "error", "content": "debugging"}\n', encoding="utf-8")
    db = sqlite3.connect(src / "project.sqlite3")
    db.execute("CREATE TABLE project_info (key TEXT, value TEXT)")
    db.executemany("INSERT INTO project_info VALUES (?, ?)", [("id", OLD_ID), ("name", "Old Name"), ("slug", "old_name")])
    db.commit()
    db.close()
    store = sqlite3.connect(src / "story_atom" / OLD_ID / "store.db")
    store.execute("PRAGMA journal_mode=WAL")
    store.execute("CREATE TABLE nodes (project TEXT, body BLOB)")
    store.execute("INSERT INTO nodes VALUES (?, ?)", (OLD_ID, b"\x01\x02"))
    store.commit()
    store.close()
    return src


def test_prepare_gives_the_demo_its_own_identity_and_no_local_paths(tmp_path, monkeypatch):
    chat = tmp_path / "chat.jsonl"
    chat.write_text('{"id": "msg_demo0001", "role": "user", "content": "A harbor at dusk."}\n', encoding="utf-8")
    monkeypatch.setattr(demo_project, "CHAT", chat)
    src = _project(tmp_path)
    bundle = tmp_path / "build" / "demo" / "harbor_light"

    result = prepare(src, bundle)

    assert result["ok"] and result["projectId"] == DEMO_ID
    manifest = json.loads((bundle / "project.json").read_text(encoding="utf-8"))
    assert manifest["id"] == DEMO_ID and manifest["name"] == DEMO_NAME and manifest["slug"] == "harbor_light"
    assert manifest["history"][0]["output_path"].startswith(ROOT_TOKEN)
    # Working leftovers and the regenerated context file are not shipped.
    assert not (bundle / "work").exists() and not (bundle / "agent.md").exists()
    # The Story Atom sandbox named after the project follows the new identity.
    assert (bundle / "story_atom" / DEMO_ID / "store.db").is_file()
    assert not (bundle / "story_atom" / f"{DEMO_ID}" / "store.db-wal").exists()
    info = dict(sqlite3.connect(bundle / "project.sqlite3").execute("SELECT key, value FROM project_info"))
    assert info == {"id": DEMO_ID, "name": DEMO_NAME, "slug": "harbor_light"}
    rows = list(sqlite3.connect(bundle / "story_atom" / DEMO_ID / "store.db").execute("SELECT project, body FROM nodes"))
    assert rows == [(DEMO_ID, b"\x01\x02")]
    # The conversation is the curated one, never the working transcript.
    assert (bundle / "chat" / "transcript.jsonl").read_text(encoding="utf-8") == chat.read_text(encoding="utf-8")
    for path in bundle.rglob("*.json"):
        assert str(tmp_path) not in path.read_text(encoding="utf-8")


def test_install_copies_once_and_points_paths_at_the_copy(tmp_path, monkeypatch):
    chat = tmp_path / "chat.jsonl"
    chat.write_text("", encoding="utf-8")
    monkeypatch.setattr(demo_project, "CHAT", chat)
    bundle = tmp_path / "bundle"
    prepare(_project(tmp_path), bundle)
    target = tmp_path / "My Projects" / "harbor_light_demo"

    first = install(bundle, target)
    again = install(bundle, target)

    assert first == {"ok": True, "path": str(target.resolve()), "installed": True}
    assert again["installed"] is False
    manifest = json.loads((target / "project.json").read_text(encoding="utf-8"))
    assert manifest["history"][0]["output_path"] == str(target.resolve() / "export" / "final_film.mp4")
    assert ROOT_TOKEN not in (target / "project.json").read_text(encoding="utf-8")


def test_install_without_a_demo_in_the_build_says_so(tmp_path):
    result = install(tmp_path / "no_bundle", tmp_path / "projects" / "harbor_light_demo")
    assert result == {"ok": False, "error": "The demo project is not included in this build."}
    assert not (tmp_path / "projects" / "harbor_light_demo").exists()


def test_a_read_only_leftover_staging_copy_is_cleared(tmp_path):
    # OneDrive marks the folders it manages read-only; Windows then refuses to delete them, which
    # left a half-installed "harbor_light_demo.installing" on the shelf.
    import os
    import stat
    staging = tmp_path / "harbor_light_demo.installing"
    (staging / "frames" / "director_boards" / "cells").mkdir(parents=True)
    (staging / "frames" / "director_boards" / "cells" / "a.png").write_bytes(b"x")
    for p in [staging / "frames" / "director_boards" / "cells" / "a.png", staging / "frames" / "director_boards" / "cells"]:
        os.chmod(p, stat.S_IREAD)
    demo_project._remove_tree(staging)
    assert not staging.exists()


def test_move_into_place_copies_when_the_rename_is_never_allowed(tmp_path, monkeypatch):
    staging = tmp_path / "demo.installing"
    (staging / "sub").mkdir(parents=True)
    (staging / "project.json").write_text("{}", encoding="utf-8")
    target = tmp_path / "demo"

    def locked(self, _target):
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(Path, "rename", locked)
    monkeypatch.setattr(demo_project.time, "sleep", lambda _s: None)
    demo_project._move_into_place(staging, target)
    assert (target / "project.json").is_file() and (target / "sub").is_dir()
    assert not staging.exists()
