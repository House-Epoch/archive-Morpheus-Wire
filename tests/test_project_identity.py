from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from core import project_identity as identity


REPO_ROOT = Path(__file__).resolve().parents[1]
CLOUD_ID = "project_01j9m7y5xd8p0k2h3n4r6s8t9v"


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False),
        encoding="utf-8",
    )


def _local(tmp_path: Path, project_id: str = "proj_0123456789ab") -> Path:
    root = tmp_path / "renamed-local-folder"
    root.mkdir()
    _write_json(
        root / "project.json",
        {
            "id": project_id,
            "name": "  Existing local name  ",
            "current_phase": "world",
        },
    )
    return root


def _cloud(
    tmp_path: Path,
    project_id: str = CLOUD_ID,
    *,
    onboarding: bool = True,
) -> Path:
    root = tmp_path / project_id
    root.mkdir()
    _write_json(
        root / "project_manifest.json",
        {
            "projectId": f"sw_lg_{project_id}",
            "projectName": "Original launch title",
            "version": 1,
            "phases": {"phase_0": {"status": "complete"}},
        },
    )
    if onboarding:
        path = root / "source_files" / "onboarding_config.json"
        path.parent.mkdir()
        # Existing whitespace and BOM must not cause normalization writes.
        payload = {
            "projectId": f"sw_lg_{project_id}",
            "projectName": "Captured onboarding title",
            "projectScopes": ["film", "comic"],
            "sourceFiles": [{"path": "source_files/source_script.txt"}],
            "rawPrompt": "Keep this captured launch context unchanged.",
        }
        path.write_bytes(
            b"\xef\xbb\xbf"
            + json.dumps(payload, indent=3, ensure_ascii=False).encode("utf-8")
            + b"\r\n"
        )
    return root


def _tree(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): (
            path.read_bytes() if path.is_file() else None
        )
        for path in root.rglob("*")
    }


def test_cloud_identity_preserves_alias_and_all_existing_bytes(
    tmp_path: Path,
) -> None:
    root = _cloud(tmp_path)
    source = root / "source_files" / "source_script.txt"
    source.write_bytes(b"Original source text.\r\n")

    store = root / "story_atom" / "fixture" / "store.db"
    store.parent.mkdir(parents=True)
    store.write_bytes(b"SQLite format 3\x00opaque fixture bytes")

    graph = store.parent / "graph" / "project_graph.json"
    _write_json(graph, {"projection": True, "nodes": []})

    before = _tree(root)
    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "ok"
    assert result["identity"] == {
        "projectId": CLOUD_ID,
        "legacyProjectId": f"sw_lg_{CLOUD_ID}",
        "format": "project_manifest",
    }
    assert result["manifest"]["version"] == 1
    assert result["display"]["name"] == "Original launch title"
    assert result["onboarding"]["projectName"] == "Captured onboarding title"
    assert not (root / "project.json").exists()
    assert _tree(root) == before

    # Reopening does not change identity or materialize any missing files.
    assert identity.inspect_project_directory(root) == result
    assert _tree(root) == before


@pytest.mark.parametrize(
    "project_id",
    [
        "proj_0123456789ab",
        "film_demo_1729000000000",
        "Film.v2",
        "_legacy",
        "-legacy",
        "film with spaces",
        "  keep surrounding spaces  ",
        "映画_v1",
        "x" * 201,
    ],
)
def test_legacy_id_is_not_replaced_by_folder_or_newer_id_rules(
    tmp_path: Path,
    project_id: str,
) -> None:
    root = _local(tmp_path, project_id)
    _write_json(
        root / "source_files" / "onboarding_config.json",
        {"projectId": project_id},
    )
    before = _tree(root)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "ok"
    assert result["identity"]["projectId"] == project_id
    assert result["identity"]["legacyProjectId"] is None
    assert result["display"]["name"] == "  Existing local name  "
    assert result["identity"]["projectId"] != root.name
    assert _tree(root) == before


@pytest.mark.parametrize(
    "project_id",
    [
        "legacy_film_1729000000000",
        "long-project-" * 5,
        "sw_lg_existing_name",
    ],
)
def test_known_scaffold_prefix_is_removed_exactly_once(
    tmp_path: Path,
    project_id: str,
) -> None:
    root = _cloud(tmp_path, project_id)
    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "ok"
    assert result["identity"]["projectId"] == project_id
    assert result["identity"]["legacyProjectId"] == f"sw_lg_{project_id}"


def test_missing_onboarding_is_not_created_or_treated_as_source_proof(
    tmp_path: Path,
) -> None:
    root = _cloud(tmp_path, onboarding=False)
    before = _tree(root)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "ok"
    assert result["onboarding"] is None
    assert not (root / "source_files").exists()
    assert _tree(root) == before
    assert "sourceComplete" not in result
    assert "executionReady" not in result


def test_agreeing_manifests_retain_the_cloud_alias(tmp_path: Path) -> None:
    root = _cloud(tmp_path)
    _write_json(
        root / "project.json",
        {"id": CLOUD_ID, "name": "Existing local display"},
    )
    before = _tree(root)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "ok"
    assert result["manifestFile"] == "project_manifest.json"
    assert result["identity"]["projectId"] == CLOUD_ID
    assert result["identity"]["legacyProjectId"] == f"sw_lg_{CLOUD_ID}"
    assert _tree(root) == before


@pytest.mark.parametrize(
    "conflict",
    ["directory", "second_manifest", "onboarding"],
)
def test_conflicting_identity_is_reported_without_repair(
    tmp_path: Path,
    conflict: str,
) -> None:
    root = _cloud(tmp_path)
    if conflict == "directory":
        renamed = tmp_path / "another-directory"
        root.rename(renamed)
        root = renamed
    elif conflict == "second_manifest":
        _write_json(
            root / "project.json",
            {"id": "proj_accidentally_initialized", "name": "Wrong identity"},
        )
    else:
        _write_json(
            root / "source_files" / "onboarding_config.json",
            {"projectId": "sw_lg_another_project"},
        )

    before = _tree(root)
    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "conflict"
    assert "identity" not in result
    assert _tree(root) == before


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"{broken", "identity_json_invalid"),
        (b"\xff", "identity_json_invalid"),
        (b"[]", "identity_json_not_object"),
        (
            b'{"id":"first","id":"second"}',
            "identity_json_invalid",
        ),
        (
            b'{"id":"proj_existing","cost":NaN}',
            "identity_json_invalid",
        ),
        (
            b'{"id":"proj_existing","cost":1e9999}',
            "identity_json_invalid",
        ),
        (
            b'{"id":"proj_existing"} trailing',
            "identity_json_invalid",
        ),
        (b"{}", "project_identifier_invalid"),
        (
            b'{"id":"__PROJECT_ID__"}',
            "project_identifier_invalid",
        ),
    ],
)
def test_invalid_manifest_is_not_missing_or_repaired(
    tmp_path: Path,
    payload: bytes,
    error: str,
) -> None:
    root = tmp_path / "invalid-project"
    root.mkdir()
    manifest = root / "project.json"
    manifest.write_bytes(payload)
    before = _tree(root)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == error
    assert "identity" not in result
    assert _tree(root) == before


@pytest.mark.parametrize(
    "project_id",
    [
        "", ".", "..", "../other", "other/path", "other\\path",
        "bad\x00id", "bad\nid", " ", "   ", "\t\r\n", "\u00a0\u2003",
        "  __PROJECT_ID__  ",
    ],
)
def test_invalid_identifiers_are_not_sanitized(
    tmp_path: Path,
    project_id: str,
) -> None:
    root = _local(tmp_path, project_id)
    before = _tree(root)
    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "project_identifier_invalid"
    assert "identity" not in result
    assert _tree(root) == before


@pytest.mark.parametrize(
    "wire_id",
    [r"\ud800", r"\udfff", r"proj_\ud800", r"\ud800x\udfff"],
)
def test_cli_rejects_lone_surrogate_identifiers_without_invalid_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    wire_id: str,
) -> None:
    root = tmp_path / "surrogate-project"
    root.mkdir()
    manifest = root / "project.json"
    raw = ('{"id":"' + wire_id + '","name":"Existing"}').encode("ascii")
    manifest.write_bytes(raw)

    assert identity.main(["--", str(root)]) == 0
    output = capsys.readouterr().out
    result = json.loads(output)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_json_invalid"
    assert "identity" not in result
    # Even a consumer emitting literal Unicode receives only valid UTF-8.
    json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert manifest.read_bytes() == raw


def test_valid_escaped_surrogate_pair_preserves_the_unicode_id(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "unicode-project"
    root.mkdir()
    manifest = root / "project.json"
    raw = b'{"id":"proj_\\ud83d\\ude80","name":"Existing"}'
    manifest.write_bytes(raw)

    assert identity.main(["--", str(root)]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result["outcome"] == "ok"
    assert result["identity"]["projectId"] == "proj_\U0001f680"
    json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert manifest.read_bytes() == raw


@pytest.mark.parametrize(
    "payload",
    [
        b'{"id":"proj_existing","name":"\\ud800"}',
        b'{"id":"proj_existing","\\udfff":"value"}',
        b'{"id":"proj_existing","nested":[{"value":"\\ud800"}]}',
    ],
)
def test_surrogates_in_returned_metadata_or_keys_are_rejected(
    tmp_path: Path,
    payload: bytes,
) -> None:
    root = tmp_path / "bad-metadata"
    root.mkdir()
    (root / "project.json").write_bytes(payload)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_json_invalid"
    json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")


@pytest.mark.parametrize("project_id", ["   ", "\u00a0\u2003", "  __PROJECT_ID__  "])
def test_cli_rejects_blank_identifiers_without_creating_a_replacement(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    project_id: str,
) -> None:
    root = _local(tmp_path, project_id)
    before = _tree(root)

    assert identity.main(["--", str(root)]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result["outcome"] == "invalid"
    assert result["error"] == "project_identifier_invalid"
    assert "identity" not in result
    json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert _tree(root) == before


def test_unknown_cloud_manifest_convention_is_not_inferred(
    tmp_path: Path,
) -> None:
    root = _cloud(tmp_path)
    _write_json(
        root / "project_manifest.json",
        {"projectId": CLOUD_ID, "projectName": "Unknown convention"},
    )
    before = _tree(root)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "project_manifest_identity_unsupported"
    assert _tree(root) == before


def test_oversized_identity_json_is_rejected_before_parsing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "large"
    root.mkdir()
    manifest = root / "project.json"
    manifest.write_bytes(b" " * 129)
    monkeypatch.setattr(identity, "MAX_IDENTITY_JSON_BYTES", 128)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_file_too_large"
    assert manifest.read_bytes() == b" " * 129


def test_nonregular_identity_file_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "nonregular"
    (root / "project.json").mkdir(parents=True)

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_file_not_regular"
    assert (root / "project.json").is_dir()


def test_missing_directory_and_empty_directory_remain_unchanged(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing"
    assert identity.inspect_project_directory(missing)["outcome"] == "missing"
    assert not missing.exists()

    empty = tmp_path / "empty"
    empty.mkdir()
    result = identity.inspect_project_directory(empty)
    assert result["outcome"] == "missing"
    assert list(empty.iterdir()) == []


def _file_symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"File symlinks are unavailable in this test environment: {exc}")


def _directory_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        # Junction creation exercises the Windows parent-directory escape
        # without requiring the file-symlink privilege.
        completed = subprocess.run(
            [
                "cmd.exe", "/d", "/c", "mklink", "/J",
                str(link), str(target),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if completed.returncode != 0:
            pytest.skip("Windows junction creation is unavailable.")
    else:
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"Directory symlinks are unavailable: {exc}")


def test_identity_file_symlink_cannot_read_outside_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.json"
    _write_json(outside, {"id": "outside_id"})
    _file_symlink(root / "project.json", outside)

    opened: list[Path] = []
    original_open = identity.os.open

    def tracked_open(path, flags, *args, **kwargs):
        opened.append(Path(path))
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(identity.os, "open", tracked_open)
    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_file_outside_project"
    assert opened == []
    assert "identity" not in result


def test_dangling_external_identity_symlink_is_not_missing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    _file_symlink(root / "project.json", tmp_path / "does-not-exist.json")

    result = identity.inspect_project_directory(root)

    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_file_outside_project"


@pytest.mark.parametrize("outside", [True, False])
def test_parent_directory_link_containment(
    tmp_path: Path,
    outside: bool,
) -> None:
    root = _cloud(tmp_path, onboarding=False)
    target = tmp_path / "external-intake" if outside else root / "stored-intake"
    target.mkdir()
    _write_json(
        target / "onboarding_config.json",
        {"projectId": f"sw_lg_{CLOUD_ID}"},
    )
    link = root / "source_files"
    _directory_link(link, target)

    try:
        result = identity.inspect_project_directory(root)
        if outside:
            assert result["outcome"] == "invalid"
            assert result["error"] == "identity_file_outside_project"
        else:
            assert result["outcome"] == "ok"
            assert result["identity"]["projectId"] == CLOUD_ID
    finally:
        # Remove only the fixture link/junction, never recursively delete it.
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


def test_file_replaced_between_stat_and_open_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _local(tmp_path)
    manifest = root / "project.json"
    replacement = root / "replacement.json"
    _write_json(replacement, {"id": "proj_replaced", "name": "Replacement"})

    original_open = identity.os.open
    replaced = False

    def replacing_open(path, flags, *args, **kwargs):
        nonlocal replaced
        if Path(path).name == "project.json" and not replaced:
            replaced = True
            os.replace(replacement, manifest)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(identity.os, "open", replacing_open)
    result = identity.inspect_project_directory(root)

    assert replaced is True
    assert result["outcome"] == "invalid"
    assert result["error"] == "identity_file_changed"
    assert "identity" not in result


def test_inspector_import_and_read_need_no_env_or_runtime_modules(
    tmp_path: Path,
) -> None:
    root = _local(tmp_path)

    script = r"""
import builtins
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
before = dict(os.environ)
original_import = builtins.__import__
blocked = {"dotenv", "web", "pipeline", "persistence"}

def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name.split(".", 1)[0] in blocked:
        raise AssertionError("Runtime/environment import attempted: " + name)
    return original_import(name, globals, locals, fromlist, level)

builtins.__import__ = guarded_import
from core.project_identity import inspect_project_directory

result = inspect_project_directory(sys.argv[2])
assert dict(os.environ) == before
assert result["outcome"] == "ok"
print(json.dumps(result["identity"]))
"""
    completed = subprocess.run(
        [
            sys.executable,
            "-I", "-B", "-S",
            "-c", script,
            str(REPO_ROOT),
            str(root),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["projectId"] == "proj_0123456789ab"


def test_cli_reports_inspection_outcomes_as_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _local(tmp_path)
    missing = tmp_path / "missing"

    assert identity.main(["--batch", "--", str(root), str(missing)]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert [item["outcome"] for item in payload["items"]] == ["ok", "missing"]
    assert payload["items"][0]["identity"]["projectId"] == "proj_0123456789ab"
    assert not missing.exists()


def test_windows_path_and_descriptor_times_compare_the_same_fact(monkeypatch):
    from types import SimpleNamespace
    import stat
    monkeypatch.setattr(identity, "os", SimpleNamespace(name="nt"))
    shared = dict(st_dev=1, st_ino=2, st_size=40, st_mtime_ns=100, st_birthtime_ns=50)
    path_stat = SimpleNamespace(**shared, st_mode=stat.S_IFREG | 0o777, st_ctime_ns=50)
    open_stat = SimpleNamespace(**shared, st_mode=stat.S_IFREG | 0o666, st_ctime_ns=100)
    changed = SimpleNamespace(**shared, st_mode=open_stat.st_mode, st_ctime_ns=101)
    assert identity._stamp(path_stat) == identity._stamp(open_stat)
    assert identity._descriptor_stamp(open_stat) != identity._descriptor_stamp(changed)
