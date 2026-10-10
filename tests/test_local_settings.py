"""Tests for local file settings and server relaunch configuration."""

import json
from pathlib import Path
import pytest

from core.local_settings import (
    DEFAULT_SETTINGS,
    get_settings_path,
    load_settings,
    save_settings,
    get_nested_setting,
    set_nested_setting,
    resolve_python_path,
)
from cli.morpheus_cli import main


def test_load_default_settings(tmp_path: Path):
    target = tmp_path / "custom_settings.json"
    loaded = load_settings(target_path=target)

    assert loaded["version"] == 1
    assert loaded["servers"]["vitePort"] == 5173
    assert loaded["servers"]["sidecarPort"] == 8002
    assert loaded["llm"]["providerId"] == "agy"
    assert loaded["llm"]["modelId"] == "gemini-3.8-flash"
    assert loaded["llm"]["reasoningEffort"] == "high"
    assert "_metadata" in loaded
    assert loaded["_metadata"]["settingsPath"] == str(target)
    assert target.is_file()


def test_get_and_set_nested_setting(tmp_path: Path):
    target = tmp_path / "nested_settings.json"
    load_settings(target_path=target)

    # Test setting values
    set_nested_setting("servers.vitePort", 5174, target_path=target)
    set_nested_setting("llm.reasoningEffort", "medium", target_path=target)
    set_nested_setting("servers.sidecarEnabled", "true", target_path=target)

    # Test reading back
    data = load_settings(target_path=target)
    assert get_nested_setting("servers.vitePort", data) == 5174
    assert get_nested_setting("llm.reasoningEffort", data) == "medium"
    assert get_nested_setting("servers.sidecarEnabled", data) is True


def test_resolve_python_path():
    resolved = resolve_python_path("auto")
    assert resolved and (Path(resolved).is_file() or resolved == "python")


def test_cli_settings_command(tmp_path: Path, monkeypatch, capsys):
    target = tmp_path / "cli_test_settings.json"
    monkeypatch.setenv("MORPHEUS_SETTINGS_FILE", str(target))

    # Test path
    ret = main(["settings", "path", "--json"])
    assert ret == 0
    captured = capsys.readouterr()
    res = json.loads(captured.out)
    assert Path(res["path"]).resolve() == target.resolve()

    # Test set
    ret = main(["settings", "set", "servers.vitePort", "5555", "--json"])
    assert ret == 0
    captured = capsys.readouterr()
    res = json.loads(captured.out)
    assert res["ok"] is True
    assert res["value"] == 5555

    # Test get specific key
    ret = main(["settings", "get", "servers.vitePort", "--json"])
    assert ret == 0
    captured = capsys.readouterr()
    res = json.loads(captured.out)
    assert res["servers.vitePort"] == 5555

    # Test get all
    ret = main(["settings", "get", "--json"])
    assert ret == 0
    captured = capsys.readouterr()
    res = json.loads(captured.out)
    assert res["servers"]["vitePort"] == 5555
