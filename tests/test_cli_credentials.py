from pathlib import Path

import pytest

from core import cli_credentials


def test_a_saved_token_persists_and_reaches_every_cli_launch(tmp_path: Path) -> None:
    store = tmp_path / "cli.env"
    cli_credentials.save("CLAUDE_CODE_OAUTH_TOKEN", "  long-lived-token\n", path=store)
    assert cli_credentials.read(store) == {"CLAUDE_CODE_OAUTH_TOKEN": "long-lived-token"}

    env = cli_credentials.apply({"PATH": "x"}, path=store)
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "long-lived-token"

    # The person's own environment wins over the file.
    env = cli_credentials.apply({"CLAUDE_CODE_OAUTH_TOKEN": "mine"}, path=store)
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "mine"

    cli_credentials.forget("CLAUDE_CODE_OAUTH_TOKEN", path=store)
    assert cli_credentials.read(store) == {}


def test_a_host_claude_session_never_leaks_into_the_studio_clis(tmp_path: Path) -> None:
    env = cli_credentials.apply({
        "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_ENTRYPOINT": "desktop",
        "CLAUDE_AGENT_SDK_VERSION": "1", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1/proxy",
        "CLAUDE_CODE_OAUTH_TOKEN": "keep", "PATH": "p",
    }, path=tmp_path / "none.env")
    assert env == {"CLAUDE_CODE_OAUTH_TOKEN": "keep", "PATH": "p"}


def test_a_base_url_the_person_set_is_kept(tmp_path: Path) -> None:
    env = cli_credentials.apply({"ANTHROPIC_BASE_URL": "https://gateway.example"}, path=tmp_path / "none.env")
    assert env["ANTHROPIC_BASE_URL"] == "https://gateway.example"


@pytest.mark.parametrize("key, value", [("SOME_OTHER_SECRET", "v"), ("CLAUDE_CODE_OAUTH_TOKEN", ""),
                                        ("CLAUDE_CODE_OAUTH_TOKEN", "a\nB=c")])
def test_only_known_well_formed_credentials_are_saved(tmp_path: Path, key: str, value: str) -> None:
    with pytest.raises(ValueError):
        cli_credentials.save(key, value, path=tmp_path / "cli.env")
