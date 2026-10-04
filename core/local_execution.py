"""Placement helpers that must not change production workflow semantics.

``local_generation_disabled`` is retired. Local, staging, and production share
one generation path (ADR-011; see ``docs/04-decisions/README.md``).
"""


def local_generation_disabled() -> bool:
    return False
