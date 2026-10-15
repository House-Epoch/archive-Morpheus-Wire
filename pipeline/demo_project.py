"""Harbor Light, the demo project the first-run tour opens.

prepare (build time): copy a finished project into a self-contained demo bundle. Working leftovers
are dropped, the copy gets its own project identity (so it never collides with the project it came
from), it is renamed, its director conversation is the curated one in demo/harbor_light_chat.jsonl,
and absolute paths become a placeholder.

install (first run): copy the bundle into the person's projects folder and fill the placeholder
with that folder, so every path in the copy points at the copy.

CLI:
    python -B -m pipeline.demo_project prepare SOURCE_PROJECT BUNDLE_DIR
    python -B -m pipeline.demo_project install BUNDLE_DIR TARGET_DIR --json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import stat
import sys
import time
from pathlib import Path
from typing import Any

from core.windows_path import path_for_io

DEMO_ID = "proj_d3e0a11ce5a1"
DEMO_NAME = "Harbor Light"
DEMO_SLUG = "harbor_light"
DEMO_FOLDER = "harbor_light_demo"
ROOT_TOKEN = "__MORPHEUS_DEMO_ROOT__"
CHAT = Path(__file__).with_name("demo") / "harbor_light_chat.jsonl"

# Working leftovers that are not part of the finished film.
SKIP_DIRS = {"work", "tmp", "covers", "__pycache__", "backups"}
SKIP_FILES = {
    "tmp_storyboard_1.png", "catalog-preview.png", "project_cover.png", "project_cover.png.receipt.json",
    # Rewritten by the director before every turn, from wherever the project then lives.
    "agent.md", "project_manifest.md",
}
SKIP_PATHS = {"references/catalog.pdf", "reports/project_cover_meta.json", "chat/transcript.jsonl"}
TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".yaml", ".yml", ".csv"}
MAX_TEXT_BYTES = 16 * 1024 * 1024


def _text_files(root: Path):
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and path.stat().st_size <= MAX_TEXT_BYTES:
            yield path


def _rewrite(path: Path, pairs: list[tuple[str, str]]) -> bool:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return False
    changed = text
    for old, new in pairs:
        changed = changed.replace(old, new)
    if changed != text:
        path.write_text(changed, encoding="utf-8")
        return True
    return False


def _rewrite_sqlite(db: Path, pairs: list[tuple[str, str]]) -> None:
    connection = sqlite3.connect(db)
    try:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
            for column in columns:
                for old, new in pairs:
                    connection.execute(
                        f'UPDATE "{table}" SET "{column}" = REPLACE("{column}", ?, ?) '
                        f'WHERE typeof("{column}") = \'text\' AND instr("{column}", ?) > 0',
                        (old, new, old),
                    )
        connection.commit()
        # One self-contained file: fold the write-ahead log in and stop using one.
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA journal_mode=DELETE")
    finally:
        connection.close()


def _root_spellings(root: Path) -> list[str]:
    windows = str(root)
    forward = windows.replace("\\", "/")
    return [
        json.dumps(windows)[1:-1],  # inside JSON strings: escaped backslashes
        windows, forward, forward.replace(" ", "%20"),
    ]


def prepare(source: Path, bundle: Path) -> dict[str, Any]:
    source = source.resolve()
    manifest = json.loads((source / "project.json").read_text(encoding="utf-8-sig"))
    old_id = manifest["id"]
    old_name = manifest.get("name") or ""
    old_slug = manifest.get("slug") or ""
    if bundle.exists():
        shutil.rmtree(bundle)

    def ignore(directory: str, names: list[str]) -> set[str]:
        relative = Path(directory).resolve().relative_to(source).as_posix()
        skipped = set()
        for name in names:
            path = f"{relative}/{name}" if relative != "." else name
            if name in SKIP_DIRS or name in SKIP_FILES or path in SKIP_PATHS or name.endswith(("-wal", "-shm")):
                skipped.add(name)
        return skipped

    # Fold each database's write-ahead log in before copying, so the copy holds every row.
    for db in [source / "project.sqlite3", *source.glob("story_atom/*/store.db")]:
        if db.is_file():
            connection = sqlite3.connect(db)
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            connection.close()
    shutil.copytree(source, bundle, ignore=ignore)

    # Paths and folders that carry the old identity take the new one.
    for path in sorted(bundle.rglob(f"*{old_id}*"), key=lambda p: len(p.parts), reverse=True):
        path.rename(path.with_name(path.name.replace(old_id, DEMO_ID)))

    pairs = [(spelling, ROOT_TOKEN) for spelling in _root_spellings(source)]
    pairs += [(old_id, DEMO_ID)]
    if old_name:
        pairs.append((old_name, DEMO_NAME))
    if old_slug:
        pairs.append((old_slug, DEMO_SLUG))
    for path in _text_files(bundle):
        _rewrite(path, pairs)
    for db in [bundle / "project.sqlite3", *bundle.glob("story_atom/*/store.db")]:
        if db.is_file():
            _rewrite_sqlite(db, pairs)

    chat = bundle / "chat" / "transcript.jsonl"
    chat.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CHAT, chat)

    # Nothing in the bundle may still point at the machine it was built on.
    machine_root = str(source.parents[1])
    leftovers = []
    for path in _text_files(bundle):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(spelling in text for spelling in _root_spellings(Path(machine_root))) or old_id in text:
            leftovers.append(path.relative_to(bundle).as_posix())
    if leftovers:
        raise RuntimeError(f"The demo still holds local paths or the old identity: {leftovers[:8]}")
    size = sum(p.stat().st_size for p in bundle.rglob("*") if p.is_file())
    return {"ok": True, "bundle": str(bundle), "projectId": DEMO_ID, "name": DEMO_NAME, "bytes": size}


def install(bundle: Path, target: Path) -> dict[str, Any]:
    """Copy the demo into `target` once. An existing demo there is left as the person has it."""
    if (target / "project.json").is_file():
        return {"ok": True, "path": str(target.resolve()), "installed": False}
    manifest = bundle / "project.json"
    if not manifest.is_file() or json.loads(manifest.read_text(encoding="utf-8-sig")).get("id") != DEMO_ID:
        return {"ok": False, "error": "The demo project is not included in this build."}
    target.parent.mkdir(parents=True, exist_ok=True)
    real = str(target.resolve())
    # Story Atom nests deeply; the extended-length form keeps a long Documents path working.
    staging = path_for_io(target.with_name(target.name + ".installing"), force=True)
    if staging.exists():
        _remove_tree(staging)
    shutil.copytree(path_for_io(bundle, force=True), staging)
    for path in _text_files(staging):
        spelling = json.dumps(real)[1:-1] if path.suffix.lower() in {".json", ".jsonl"} else real.replace("\\", "/")
        _rewrite(path, [(ROOT_TOKEN, spelling)])
    _move_into_place(staging, path_for_io(target, force=True))
    return {"ok": True, "path": real, "installed": True}


def _remove_tree(path: Path) -> None:
    """rmtree that also removes read-only entries. OneDrive marks the folders it manages
    read-only, and Windows refuses to delete a read-only folder ("Access is denied")."""
    def clear_and_retry(func, failed, _exc):
        os.chmod(failed, stat.S_IWRITE)
        func(failed)
    shutil.rmtree(path, onexc=clear_and_retry)


def _move_into_place(staging: Path, target: Path) -> None:
    """Rename the finished copy into place. A sync client (OneDrive) can hold a fresh folder for
    a few seconds, so retry; if it never lets go, copy across and drop the staging copy."""
    for attempt in range(10):
        try:
            staging.rename(target)
            return
        except PermissionError:
            time.sleep(0.5 * (attempt + 1))
    shutil.copytree(staging, target)
    _remove_tree(staging)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="demo_project")
    commands = parser.add_subparsers(dest="command", required=True)
    p_prepare = commands.add_parser("prepare")
    p_prepare.add_argument("source", type=Path)
    p_prepare.add_argument("bundle", type=Path)
    p_install = commands.add_parser("install")
    p_install.add_argument("bundle", type=Path)
    p_install.add_argument("target", type=Path)
    p_install.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = prepare(args.source, args.bundle) if args.command == "prepare" else install(args.bundle, args.target)
    except Exception as error:  # surfaced to the studio as a plain message
        result = {"ok": False, "error": str(error)[:400]}
    sys.stdout.write(json.dumps(result) + "\n")
    # install reports a missing demo as a result the studio shows; prepare fails the build.
    return 0 if result.get("ok") or args.command == "install" else 1


if __name__ == "__main__":
    raise SystemExit(main())
