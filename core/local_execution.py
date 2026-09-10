"""Placement helpers that must not change production workflow semantics.

``local_generation_disabled`` is retired. Local, staging, and production share
one generation path. See ``docs/04-decisions/ADR-011 One runtime architecture.md``.
"""


def local_generation_disabled() -> bool:
    return False
