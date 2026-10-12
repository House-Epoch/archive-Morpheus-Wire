"""A fan-out's shared prefix must not move under the agent that is writing.

Behaviour 2 stops a run when two calls of one fan-out hash segments 1..8
differently, because a moving prefix un-caches every call behind it and nothing
in any artifact would say so. The assertion was right; what could move the
prefix was assembling it fresh per call.

`the cut so far` (segment 6, inside the hashed region) serializes
`_minted_at("4") + _minted_at("5")` straight out of the store. `blocking_agent`
runs at wave 7, fans out per chunk, and patches `position,bearing` onto the
`frame_` and `panel_` nodes that registry prints — so its own first call
changed the prefix its second call assembled, and the run stopped.

Live on 2026-08-11: a comic that had authored all 3 pages and 12 panels died at
wave 7 with `page_0002` assembling `237ffd95` against a priming call's
`36a2a853`. Re-running produced two *different* hashes again, which is the tell
that the input was moving rather than that one page was odd.

These pin the property, not the incident: assemble the registries once and hand
them to every call of the fan-out, and the prefix stands still no matter what
the agent writes while it runs.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from storyatom.context import assembly
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store

SOURCE = (
    "Wren carried the sealed promise up the tower stair.\n"
    "The crow came with her, as it had since the first day.\n"
    '"Nineteen years," the clerk said, and turned the ledger round.\n'
)


@dataclass(frozen=True)
class Spec:
    """The two attributes `assembly.build` reads off an AgentSpec."""

    name: str
    wave: str


class PrefixStandsStillAcrossAFanOut(unittest.TestCase):
    """Segments 1..8 are the shared prefix; only 9 and 10 may vary."""

    def _fixture(self) -> tuple[Store, Grid, object]:
        grid = Grid(rows=reflow(SOURCE, "tower.txt"), files=["tower.txt"])
        store = Store(Path(":memory:"), "tower")
        self.addCleanup(store.close)
        policy = resolve_policy(
            "balanced", "comic", project="tower", run="r1", frame_budget=24
        )
        return store, grid, policy

    def _write_panel(self, store: Store, cid: str, **fields: object) -> None:
        """A node in `the cut so far` — minted at wave 5, printed in segment 6."""
        store.write_node(
            cid=cid,
            type="panel",
            wave="5",
            authored_by="panel_agent",
            run="r1",
            fields={"cid": cid, **fields},
            scope="comic",
        )

    def _build(self, store, grid, policy, *, registries=None):
        return assembly.build(
            store=store,
            grid=grid,
            agent=Spec(name="blocking_agent", wave="7"),
            policy=policy,
            role_prompt="# blocking_agent\n\nPlace every subject.\n",
            output_mandate="# OUTPUT\n",
            role_anchor="",
            ask="Block it.",
            registries=registries,
        )

    def test_a_write_into_its_own_registry_used_to_move_the_prefix(self) -> None:
        """The hazard itself, stated as a test so it cannot come back unnoticed."""
        store, grid, policy = self._fixture()
        self._write_panel(store, "panel_0001", position="left")

        before = self._build(store, grid, policy).prefix_hash
        # The fan-out's own work: blocking patches position onto the next panel.
        self._write_panel(store, "panel_0002", position="right")
        after = self._build(store, grid, policy).prefix_hash

        self.assertNotEqual(
            before,
            after,
            "reading the registries per call must reflect the store — if this "
            "ever stops being true the fix below is being tested against nothing",
        )

    def test_shared_registries_hold_the_prefix_still(self) -> None:
        """The fix: assemble 3..6 once, hand them to every call of the fan-out."""
        store, grid, policy = self._fixture()
        self._write_panel(store, "panel_0001", position="left")

        shared = assembly.registry_segments(store, "7", policy=policy)
        priming = self._build(store, grid, policy, registries=shared).prefix_hash

        # Everything blocking_agent does to its own load-bearing nodes while the
        # fan-out is open: supersede one, add another.
        self._write_panel(store, "panel_0001", position="centre", bearing="north")
        self._write_panel(store, "panel_0002", position="right")

        for target in ("page_0002", "page_0003"):
            with self.subTest(target=target):
                self.assertEqual(
                    self._build(store, grid, policy, registries=shared).prefix_hash,
                    priming,
                    f"{target} must assemble the priming call's prefix exactly",
                )

    def test_sharing_changes_nothing_a_call_is_allowed_to_vary(self) -> None:
        """Only 1..8 are frozen. The slice and the ask still move per call."""
        store, grid, policy = self._fixture()
        self._write_panel(store, "panel_0001", position="left")
        shared = assembly.registry_segments(store, "7", policy=policy)

        first = self._build(store, grid, policy, registries=shared)
        second = assembly.build(
            store=store,
            grid=grid,
            agent=Spec(name="blocking_agent", wave="7"),
            policy=policy,
            role_prompt="# blocking_agent\n\nPlace every subject.\n",
            output_mandate="# OUTPUT\n",
            role_anchor="",
            slice_text="PAGE 2",
            ask="Block page 2.",
            registries=shared,
        )
        self.assertEqual(first.prefix_hash, second.prefix_hash)
        self.assertNotEqual(first.user, second.user)

    def test_omitting_registries_keeps_the_previous_behaviour(self) -> None:
        """The parameter is additive: every existing caller is unaffected."""
        store, grid, policy = self._fixture()
        self._write_panel(store, "panel_0001", position="left")

        explicit = self._build(
            store,
            grid,
            policy,
            registries=assembly.registry_segments(store, "7", policy=policy),
        )
        implicit = self._build(store, grid, policy)
        self.assertEqual(explicit.prefix_hash, implicit.prefix_hash)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
