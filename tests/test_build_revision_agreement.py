"""Web and worker must resolve the SAME build revision.

web stamps payload.dispatch_revision; the worker passes its own
WORKER_BUILD_REVISION to claim_morpheuswire_pipeline_job. Every branch of that
RPC -- strict_queued, stale_queued_revision AND stale_running -- requires
`normalized_worker_revision <> 'dev'` before it will match a concrete row
revision. So if web stamps something concrete while the worker resolves "dev",
the row is permanently unclaimable and NO rescue branch can fire. The block is
in SQL, so the symptom is silence: no release event, no error, just a job that
is never picked up.

web used to take the first non-empty env var, truncate to 12 and stamp it
verbatim, while the worker validated against ^[0-9a-fA-F]{7,40}$ and lowercased.
"""

from __future__ import annotations

import pytest

from persistence.pipeline_jobs import _current_service_build_revision
from web.sidecar_worker_payloads import service_build_revision

_ENV_KEYS = (
    "MORPHEUSWIRE_BUILD_REVISION",
    "RAILWAY_GIT_COMMIT_SHA",
    "GIT_COMMIT_SHA",
    "SOURCE_COMMIT",
)


@pytest.fixture(autouse=True)
def _clear_revision_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize(
    "value",
    [
        "a1b2c3d4e5f6",                                # lower-hex sha prefix
        "A1B2C3D4E5F6",                                # upper-hex sha prefix
        "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",    # full 40-char sha
        "dev",                                          # explicit open pin
        "",                                             # unset
        "550e8400-e29b-41d4-a716-446655440000",         # deployment UUID
        "not-a-sha-at-all",                             # junk
        "  a1b2c3d4e5f6  ",                             # padded
    ],
)
def test_web_and_worker_agree_for_every_env_shape(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", value)
    assert service_build_revision() == _current_service_build_revision()


def test_a_deployment_uuid_never_stamps_a_concrete_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The deadlock case: concrete row revision + 'dev' worker = unclaimable."""
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "550e8400-e29b-41d4-a716-446655440000")
    assert service_build_revision() == "dev"


def test_uppercase_sha_is_lowercased_on_both_sides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Case mismatch cost the 10-minute stale_queued_revision rescue per job."""
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "A1B2C3D4E5F6A1B2")
    assert service_build_revision() == "a1b2c3d4e5f6"
    assert service_build_revision() == _current_service_build_revision()


def test_unset_environment_resolves_to_the_open_pin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert service_build_revision() == "dev"
