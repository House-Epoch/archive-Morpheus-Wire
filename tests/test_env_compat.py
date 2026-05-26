"""Tests for the SCREENWIRE_*↔MORPHEUSWIRE_* env-var compat layer."""

from __future__ import annotations

import pytest

from core import env_compat


@pytest.fixture
def isolated_env() -> dict[str, str]:
    """Fresh mapping per test — never touch os.environ."""
    return {}


def test_apply_populates_canonical_from_legacy(isolated_env: dict[str, str]) -> None:
    isolated_env["SCREENWIRE_LOG_LEVEL"] = "DEBUG"
    populated = env_compat.apply_env_compat_layer(environ=isolated_env)
    assert populated == 1
    assert isolated_env["MORPHEUSWIRE_LOG_LEVEL"] == "DEBUG"
    assert isolated_env["SCREENWIRE_LOG_LEVEL"] == "DEBUG"


def test_apply_populates_legacy_from_canonical(isolated_env: dict[str, str]) -> None:
    isolated_env["MORPHEUSWIRE_PROJECTS_ROOT"] = "/tmp/projects"
    populated = env_compat.apply_env_compat_layer(environ=isolated_env)
    assert populated == 1
    assert isolated_env["SCREENWIRE_PROJECTS_ROOT"] == "/tmp/projects"


def test_apply_is_idempotent_when_pairs_in_sync(isolated_env: dict[str, str]) -> None:
    """Idempotency is implicit: second call finds nothing to do and returns 0.

    Important behavior change from the original flag-based design: the
    function ALWAYS rescans (no _APPLIED_FLAG short-circuit), so post-init
    mutations are picked up on the next call. See
    test_apply_resyncs_after_legacy_added_post_init for the load-bearing
    regression case.
    """
    isolated_env["SCREENWIRE_LOG_LEVEL"] = "DEBUG"
    first = env_compat.apply_env_compat_layer(environ=isolated_env)
    second = env_compat.apply_env_compat_layer(environ=isolated_env)
    assert first == 1
    assert second == 0  # nothing to do — both sides now agree


def test_apply_resyncs_after_legacy_added_post_init(isolated_env: dict[str, str]) -> None:
    """Reviewer-flagged bug (PR #114): the original one-shot flag locked
    out re-sync, so a SCREENWIRE_* set AFTER apply was never mirrored to
    its MORPHEUSWIRE_* sibling. With the flag removed, the next apply call
    populates the canonical mirror.
    """
    # First apply: nothing to do (empty env).
    assert env_compat.apply_env_compat_layer(environ=isolated_env) == 0
    # Some downstream code writes the legacy name directly (bypassing
    # dual_write — e.g. a per-request mutation).
    isolated_env["SCREENWIRE_CURRENT_PROJECT_ID"] = "proj-42"
    assert "MORPHEUSWIRE_CURRENT_PROJECT_ID" not in isolated_env
    # Re-applying the compat layer picks the mutation up.
    populated = env_compat.apply_env_compat_layer(environ=isolated_env)
    assert populated == 1
    assert isolated_env["MORPHEUSWIRE_CURRENT_PROJECT_ID"] == "proj-42"


def test_resync_alias_is_apply(isolated_env: dict[str, str]) -> None:
    # The alias exists to make call-site intent explicit; behavior is identical.
    assert env_compat.resync_env_compat_layer is env_compat.apply_env_compat_layer


def test_apply_does_not_clobber_already_set_pair(isolated_env: dict[str, str]) -> None:
    isolated_env["SCREENWIRE_LOG_LEVEL"] = "DEBUG"
    isolated_env["MORPHEUSWIRE_LOG_LEVEL"] = "INFO"
    env_compat.apply_env_compat_layer(environ=isolated_env)
    # Both already-set — leave them alone.
    assert isolated_env["SCREENWIRE_LOG_LEVEL"] == "DEBUG"
    assert isolated_env["MORPHEUSWIRE_LOG_LEVEL"] == "INFO"


def test_get_env_prefers_canonical(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_LOG_LEVEL", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOG_LEVEL", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_LOG_LEVEL", "WARN")
    monkeypatch.setenv("SCREENWIRE_LOG_LEVEL", "DEBUG")
    assert env_compat.get_env("MORPHEUSWIRE_LOG_LEVEL") == "WARN"


def test_get_env_falls_back_to_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_LOG_LEVEL", raising=False)
    monkeypatch.setenv("SCREENWIRE_LOG_LEVEL", "DEBUG")
    assert env_compat.get_env("MORPHEUSWIRE_LOG_LEVEL") == "DEBUG"


def test_get_env_returns_default_when_neither_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_LOG_LEVEL", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOG_LEVEL", raising=False)
    assert env_compat.get_env("MORPHEUSWIRE_LOG_LEVEL", default="INFO") == "INFO"


def test_dual_write_sets_both_names(isolated_env: dict[str, str]) -> None:
    env_compat.dual_write_env(
        "MORPHEUSWIRE_CURRENT_PROJECT_ID", "abc-123", environ=isolated_env
    )
    assert isolated_env["MORPHEUSWIRE_CURRENT_PROJECT_ID"] == "abc-123"
    assert isolated_env["SCREENWIRE_CURRENT_PROJECT_ID"] == "abc-123"


def test_dual_write_unknown_var_just_sets_canonical(isolated_env: dict[str, str]) -> None:
    env_compat.dual_write_env("MORPHEUSWIRE_NOT_IN_MAP", "v", environ=isolated_env)
    assert isolated_env["MORPHEUSWIRE_NOT_IN_MAP"] == "v"
    # No legacy mirror — that's expected when the var isn't in the alias map.
    assert "SCREENWIRE_NOT_IN_MAP" not in isolated_env


def test_dual_write_dict_bulk(isolated_env: dict[str, str]) -> None:
    env_compat.dual_write_env_dict(
        {
            "MORPHEUSWIRE_CURRENT_PROJECT_ID": "p",
            "MORPHEUSWIRE_CURRENT_RUN_ID": "r",
            "MORPHEUSWIRE_CURRENT_PHASE": "phase_3",
        },
        environ=isolated_env,
    )
    for canonical, legacy in (
        ("MORPHEUSWIRE_CURRENT_PROJECT_ID", "SCREENWIRE_CURRENT_PROJECT_ID"),
        ("MORPHEUSWIRE_CURRENT_RUN_ID", "SCREENWIRE_CURRENT_RUN_ID"),
        ("MORPHEUSWIRE_CURRENT_PHASE", "SCREENWIRE_CURRENT_PHASE"),
    ):
        assert isolated_env[canonical] == isolated_env[legacy]


def test_subprocess_boundary_names_are_all_in_alias_map() -> None:
    # Guard against drift: every CURRENT_* legacy name must have a canonical
    # mapping, otherwise dual_write would silently set only the canonical.
    for legacy in env_compat.SUBPROCESS_BOUNDARY_LEGACY_NAMES:
        assert legacy in env_compat.LEGACY_TO_CANONICAL, (
            f"{legacy} is marked as a subprocess-boundary var but has no "
            "canonical alias in LEGACY_TO_CANONICAL."
        )


def test_alias_map_canonical_form_is_morpheuswire() -> None:
    # Every canonical name should start with MORPHEUSWIRE_, every legacy
    # name should start with SCREENWIRE_. Guards against typo regressions.
    for legacy, canonical in env_compat.LEGACY_TO_CANONICAL.items():
        assert legacy.startswith("SCREENWIRE_"), legacy
        assert canonical.startswith("MORPHEUSWIRE_"), canonical
        # Pair sanity: same suffix after the prefix.
        assert legacy[len("SCREENWIRE_") :] == canonical[len("MORPHEUSWIRE_") :], (
            legacy,
            canonical,
        )
