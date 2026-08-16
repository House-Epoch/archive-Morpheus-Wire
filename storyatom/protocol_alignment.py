"""Current protocol overrides while the v1.5 canon table is being retired.

The historical table in :mod:`storyatom.canon` is intentionally large and still
contains two pre-alignment rows. Runtime callers use ``canon.NAMESPACES`` and
``canon.TAG_VOCABULARY`` as the public protocol. Apply the final architecture in
one explicit place so validation, context registries, diagnostics and prompts
all observe the same ownership/wave truth.

This module contains no semantic inference. It only reconciles static protocol
metadata with the machine scheduler.
"""
from __future__ import annotations

from dataclasses import replace


def apply() -> None:
    from storyatom import canon

    canon.NAMESPACES["xtr_"] = replace(
        canon.NAMESPACES["xtr_"], agent="body_roster_agent", wave="2"
    )
    canon.NAMESPACES["crd_"] = replace(
        canon.NAMESPACES["crd_"], agent="body_roster_agent", wave="2"
    )
    canon.NAMESPACES["arc_"] = replace(
        canon.NAMESPACES["arc_"], agent="arc_agent", wave="3.4"
    )

    waves = list(canon.TAG_VOCABULARY["wave"])
    if "3.4" not in waves:
        insert_at = waves.index("3.5") if "3.5" in waves else len(waves)
        waves.insert(insert_at, "3.4")
        canon.TAG_VOCABULARY["wave"] = tuple(waves)
