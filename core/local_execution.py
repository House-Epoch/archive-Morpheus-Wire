"""Local cloud verification may save inputs without dispatching paid work."""
import os


def local_generation_disabled() -> bool:
    truthy = {"1", "true", "yes", "on"}
    return (
        str(os.getenv("MORPHEUSWIRE_LOCAL_DEV") or "").strip().lower() in truthy
        and str(os.getenv("MORPHEUSWIRE_LOCAL_ALLOW_GENERATION") or "").strip().lower() not in truthy
    )
