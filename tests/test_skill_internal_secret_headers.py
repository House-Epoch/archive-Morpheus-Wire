"""The standalone sw_* skill scripts must authenticate to /internal/*.

web.sidecar_app._internal_shared_secret_guard rejects every /internal/* call
that does not carry X-MorpheusWire-Internal-Secret once
MORPHEUSWIRE_INTERNAL_SHARED_SECRET is provisioned (which the Dockerfile forces
on for hosted deploys via MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET=1).

These scripts use one dependency-light header helper. An older inlined copy
silently omitted the secret. Live effect: every project cover fell back to
the local poster with
"401 Unauthorized for url 'http://127.0.0.1:8000/internal/fresh-generation'"
recorded in reports/project_cover_meta.json, and Phase-6 video/transition
generation failed the same way. Nothing failed loudly, so it went unnoticed.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from core.registered_claim_context import CLAIM_FIELDS

SKILLS_DIR = Path(__file__).resolve().parents[1] / "pipeline" / "agent" / "skills"

# Every extensionless skill script that POSTs to /internal/*. Keep in sync
# with the actual `_usage_job_headers` consumers under pipeline/agent/skills.
INTERNAL_API_SKILLS = (
    "sw_edit_image",
    "sw_extend_video",
    "sw_fresh_generation",
    "sw_generate_frame",
    "sw_generate_image",
    "sw_generate_transition",
    "sw_generate_video",
)


def _load_skill(name: str):
    """Import an extensionless skill script as a module."""
    path = SKILLS_DIR / name
    spec = importlib.util.spec_from_loader(
        f"_skill_{name}",
        loader=importlib.machinery.SourceFileLoader(f"_skill_{name}", str(path)),
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


@pytest.mark.parametrize("skill", INTERNAL_API_SKILLS)
def test_skill_forwards_internal_shared_secret(skill, monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET", "s3cr3t-value")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID", "usage-job-1")

    headers = _load_skill(skill)._usage_job_headers()

    assert headers["X-MorpheusWire-Internal-Secret"] == "s3cr3t-value"
    assert headers["X-MorpheusWire-Usage-Job-Id"] == "usage-job-1"


@pytest.mark.parametrize("skill", INTERNAL_API_SKILLS)
def test_skill_omits_headers_when_unset(skill, monkeypatch):
    """Local dev leaves both unset; sending empty header values would fail the
    guard's constant-time compare rather than skipping it."""
    monkeypatch.delenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID", raising=False)

    assert _load_skill(skill)._usage_job_headers() == {}


@pytest.mark.parametrize("skill", INTERNAL_API_SKILLS)
def test_skill_forwards_secret_without_usage_job(skill, monkeypatch):
    """Cover generation runs outside a usage job on some paths; the secret must
    still travel or the call 401s."""
    monkeypatch.setenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET", "s3cr3t-value")
    monkeypatch.delenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID", raising=False)

    headers = _load_skill(skill)._usage_job_headers()

    assert headers == {"X-MorpheusWire-Internal-Secret": "s3cr3t-value"}


@pytest.mark.parametrize("skill", INTERNAL_API_SKILLS)
def test_skill_forwards_entire_registered_claim(skill, monkeypatch):
    values = {"job_id": str(uuid4()), "project_id": "project_live",
              "owner_id": str(uuid4()), "fence_token": str(uuid4()),
              "fence_version": "2", "input_revision": "a" * 64}
    for name, (env_name, _) in CLAIM_FIELDS.items():
        monkeypatch.setenv(env_name, values[name])
    headers = _load_skill(skill)._usage_job_headers()
    for name, (_, header) in CLAIM_FIELDS.items():
        assert headers[header] == values[name]
