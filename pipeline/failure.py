from __future__ import annotations

import hashlib
import re

PHASE_4_REFERENCES_BLOCKED_EXIT_CODE = 42
PHASE_6_VIDEO_BLOCKED_EXIT_CODE = 43

FAILURE_PYDANTIC_MARKERS: tuple[str, ...] = (
    "pydantic.validationerror",
    "pydantic_core._pydantic_core.validationerror",
    "graph contract validation failed",
)
FAILURE_REPLICATE_MARKERS: tuple[str, ...] = (
    "replicate.exceptions.replicateerror",
    "replicate prediction failed",
    "prediction.error",
)
FAILURE_XAI_MARKERS: tuple[str, ...] = (
    "xai",
    "openai.apierror",
)
FAILURE_OOM_MARKERS: tuple[str, ...] = (
    "memoryerror",
)
FAILURE_DISK_FULL_MARKERS: tuple[str, ...] = (
    "oserror: [errno 28]",
    "no space left on device",
)
FAILURE_GRAPH_VALIDATION_MARKERS: tuple[str, ...] = (
    "phase 3 video-direction validation failed",
    "phase 3 graph validation failed",
    "phase 3 dialogue validation failed",
    "phase 3 cast continuity validation failed",
    "graph_validate_video_direction",
    "graph_validate_dialogue",
    "graph_validate_continuity",
    "graph_validate_contracts",
    "[pipeline halt]",
    "validator reported:",
)
FAILURE_PIPELINE_FAIL_MARKERS: tuple[str, ...] = (
    "fail: phase",
    "fail: prerequisite not met",
    "fail: cannot run phase",
    "fail: project_manifest.json",
    "fail: onboarding_config.json",
    "fail: no story source",
    "fail: could not detect any scenes",
    "fail: prompt file not found",
    "fail: server did not come up",
)


def compute_stderr_signature(lines: list[str], *, width: int = 20) -> str:
    if not lines:
        return ""
    tail = lines[-width:]
    normalised: list[str] = []
    for raw in tail:
        stripped = re.sub(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b", "<ts>", raw)
        stripped = re.sub(r"\b(?:PID|pid)[=:\s]+\d+\b", "<pid>", stripped)
        stripped = re.sub(r"0x[0-9a-fA-F]{6,}", "<hex>", stripped)
        stripped = re.sub(r"[A-Za-z]:\\[^\s]+|/[^\s]+/", "<path>/", stripped)
        stripped = stripped.strip()
        if stripped:
            normalised.append(stripped)
    if not normalised:
        return ""
    digest = hashlib.sha1("\n".join(normalised).encode("utf-8", errors="ignore")).hexdigest()
    return digest[:16]


def classify_failure_cause(
    stderr_tail: list[str],
    return_code: int,
    stdout_tail: list[str] | None = None,
) -> str:
    if return_code == PHASE_4_REFERENCES_BLOCKED_EXIT_CODE:
        return "phase_4_references_blocked"
    if return_code == PHASE_6_VIDEO_BLOCKED_EXIT_CODE:
        return "phase_6_video_generation_blocked"

    err_tail = list(stderr_tail[-40:]) if stderr_tail else []
    out_tail = list(stdout_tail[-40:]) if stdout_tail else []
    non_empty = [line for line in err_tail if line.strip()]
    joined_err = "\n".join(err_tail).lower()
    joined_out = "\n".join(out_tail).lower()
    joined_all = f"{joined_err}\n{joined_out}"

    if any(marker in joined_all for marker in FAILURE_PYDANTIC_MARKERS):
        return "pydantic_validation"
    if any(marker in joined_all for marker in FAILURE_REPLICATE_MARKERS):
        return "replicate_api"
    if any(marker in joined_all for marker in FAILURE_XAI_MARKERS):
        return "xai_api"
    if any(marker in joined_all for marker in FAILURE_OOM_MARKERS):
        return "oom"
    if return_code == -9 and (
        not non_empty
        or all(line.strip().lower() == "killed" for line in non_empty)
    ):
        return "oom"
    if any(marker in joined_all for marker in FAILURE_DISK_FULL_MARKERS):
        return "disk_full"
    if "httpx.readtimeout" in joined_all and "supabase.co" in joined_all:
        return "supabase_timeout"
    if any(marker in joined_all for marker in FAILURE_GRAPH_VALIDATION_MARKERS):
        return "graph_validation"
    if any(marker in joined_all for marker in FAILURE_PIPELINE_FAIL_MARKERS):
        return "pipeline_fail"
    return "unknown"
