"""Every 2_emit.md is in section order and its worked example is valid syntax.

The loop lives in `scripts/check_emit_syntax.py` so it can be run by hand.
This file is the same loop as a test: one failure names the agent and the
first fault, rather than burying it in a script exit code.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from check_emit_syntax import (  # noqa: E402
    agents_on_disk,
    check_example,
    check_order,
    emit_names,
)
from storyatom.agents.roles import default_prompts  # noqa: E402
from storyatom.waves.spec import AGENTS  # noqa: E402

PROMPTS = default_prompts()


class EveryEmitIsInOrderAndValid(unittest.TestCase):
    def test_every_emit_file(self) -> None:
        for agent in agents_on_disk():
            spec = AGENTS.get(agent)
            text = PROMPTS.emit_path(agent).read_text(encoding="utf-8")
            faults = check_order(agent, text, spec)
            faults.extend(check_example(agent, spec, emit_names(text)))
            with self.subTest(agent=agent):
                self.assertEqual(faults, [])


if __name__ == "__main__":
    unittest.main()
