"""Current protocol overrides while the historical canon table is retired.

Runtime callers use ``canon.NAMESPACES`` and ``canon.TAG_VOCABULARY`` as the
public protocol. This module reconciles static metadata with the current machine
scheduler without changing semantic content.
"""
from __future__ import annotations

from dataclasses import replace


def apply() -> None:
    from storyatom import canon

    canon.NAMESPACES["xtr_"] = replace(
        canon.NAMESPACES["xtr_"], agent="body_roster_agent", wave="2.2"
    )
    canon.NAMESPACES["crd_"] = replace(
        canon.NAMESPACES["crd_"], agent="body_roster_agent", wave="2.2"
    )
    canon.NAMESPACES["arc_"] = replace(
        canon.NAMESPACES["arc_"], agent="arc_agent", wave="3.4"
    )

    waves = list(canon.TAG_VOCABULARY["wave"])
    for value, before in (("2.2", "2.5"), ("3.4", "3.5")):
        if value not in waves:
            insert_at = waves.index(before) if before in waves else len(waves)
            waves.insert(insert_at, value)
    canon.TAG_VOCABULARY["wave"] = tuple(waves)
