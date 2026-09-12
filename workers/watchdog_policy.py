"""Worker timeout policy composed from the provider adapter's contract."""
import os

from pipeline.storyatom.adapter import DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS, DEFAULT_TIMEOUT_SECONDS


def outline_watchdog_seconds() -> float:
    """One provider lane, adapter persistence grace, then worker save margin."""
    provider = float(os.getenv("OPENAI_REQUEST_TIMEOUT_SECONDS") or DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS)
    minimum = max(provider + 120, DEFAULT_TIMEOUT_SECONDS) + 120
    return max(minimum, float(os.getenv("MORPHEUSWIRE_WORKER_OUTLINE_WATCHDOG_SECONDS") or minimum))
