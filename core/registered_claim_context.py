"""Small, dependency-free transport for a fenced registered producer claim.

These fields identify a claim; the sidecar must validate them against SQL.
They never authorize a filesystem path by themselves.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping
from uuid import UUID, uuid5


CLAIM_FIELDS = {
    "job_id": ("MORPHEUSWIRE_REGISTERED_JOB_ID", "X-MorpheusWire-Registered-Job-Id"),
    "project_id": ("MORPHEUSWIRE_REGISTERED_PROJECT_ID", "X-MorpheusWire-Registered-Project-Id"),
    "owner_id": ("MORPHEUSWIRE_REGISTERED_OWNER_ID", "X-MorpheusWire-Registered-Owner-Id"),
    "fence_token": ("MORPHEUSWIRE_REGISTERED_FENCE_TOKEN", "X-MorpheusWire-Registered-Fence-Token"),
    "fence_version": ("MORPHEUSWIRE_REGISTERED_FENCE_VERSION", "X-MorpheusWire-Registered-Fence-Version"),
    "input_revision": ("MORPHEUSWIRE_REGISTERED_INPUT_REVISION", "X-MorpheusWire-Registered-Input-Revision"),
}


def claim_headers_from_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if env is None else env
    values = {name: str(source.get(env_name) or "").strip()
              for name, (env_name, _) in CLAIM_FIELDS.items()}
    if not any(values.values()):
        return {}
    if not all(values.values()):
        raise ValueError("registered claim transport is incomplete")
    return {header: values[name] for name, (_, header) in CLAIM_FIELDS.items()}


def claim_from_headers(headers: Mapping[str, str]) -> dict[str, str] | None:
    values = {name: str(headers.get(header) or "").strip()
              for name, (_, header) in CLAIM_FIELDS.items()}
    if not any(values.values()):
        return None
    if not all(values.values()):
        raise ValueError("registered claim transport is incomplete")
    try:
        for key in ("job_id", "owner_id", "fence_token"):
            canonical = str(UUID(values[key]))
            if canonical != values[key]:
                raise ValueError("registered claim UUID is noncanonical")
            values[key] = canonical
        version = int(values["fence_version"])
    except (TypeError, ValueError) as exc:
        raise ValueError("registered claim identity is malformed") from exc
    if version < 1 or str(version) != values["fence_version"]:
        raise ValueError("registered claim fence version is malformed")
    if not values["project_id"] or len(values["project_id"]) > 180:
        raise ValueError("registered claim project is malformed")
    if not values["input_revision"] or len(values["input_revision"]) > 256:
        raise ValueError("registered claim input revision is malformed")
    return values


def registered_claim_root(projects_root: Path, *, job_id: str, owner_id: str,
                          fence_token: str, fence_version: int) -> Path:
    job = UUID(job_id)
    owner = UUID(owner_id)
    fence = UUID(fence_token)
    if type(fence_version) is not int or fence_version < 1:
        raise ValueError("registered claim fence is invalid")
    claim_key = uuid5(job, f"{owner}:{fence_version}:{fence}").hex
    return Path(projects_root) / ".registered_claims" / claim_key
