"""Wave 5 of the contract — who runs when, and the loop that runs them.

`spec` is the agent table: twenty-eight rows, machine-readable, the half of the
Agent Roster a runner can dispatch on. Only `spec` is re-exported here, because
it is the one module in this package with no I/O, no client and no store — a
caller that wants to know which agents a wave holds should not have to import
an async runner to find out.
"""

from storyatom.waves.spec import (
    AGENTS,
    DEEPSEEK_WAVES,
    IMAGE_WAVES,
    WAVE_ORDER,
    AgentSpec,
    agents_at,
    agents_for,
    fanout_over_for,
    owner_of_namespace,
)

__all__ = [
    "AGENTS",
    "DEEPSEEK_WAVES",
    "IMAGE_WAVES",
    "WAVE_ORDER",
    "AgentSpec",
    "agents_at",
    "agents_for",
    "fanout_over_for",
    "owner_of_namespace",
]
