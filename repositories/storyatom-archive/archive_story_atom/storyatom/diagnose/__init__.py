"""The layer that reads what the agents actually wrote.

The unit tests prove the MODULES work. They do not prove the AGENTS WRITE
CORRECTLY, and a live run over a real episode passed 496 tests while producing a
graph two thirds destroyed: 212 frames emitted and 70 surviving, zero `evt_`
nodes, one agent's entire output silently rejected. Every fault was a SHAPE
failure sitting in artifacts on disk that nobody was reading.

This package reads them. It is not a gate: it does not stop a run, fail a build
or block a wave. It observes, it records, and it hands a person something to
read — and every finding it produces names the role prompt and the section that
should change, because the loop it closes is *run → read the record → edit a
role prompt → run again → compare*.

The governing rule is in `checks`: **observe SHAPE, never judge CONTENT.**

Four modules, and the split is what stops any one of them growing a second job.
`checks` finds the deviations, `record` observes a sandbox into one dated
`Record` and keeps the earlier ones, and `report` renders a record for a person
about to tune a prompt. Nothing renders in `checks` and nothing observes in
`report` — a report that could go and look could disagree with the record it
claims to be printing.

`landing` is the fourth and it answers a different question from the other
three. They ask whether what an agent wrote was the right SHAPE; it asks whether
the run came down where the frame budget asked it to — the counts, which side of
the band each fell on, and the two rates the arithmetic is built on. It reports
the miss and never corrects it, for the same reason nothing else here does.

`storyatom check` is the surface, and it always exits zero. The reason is
written at `cli.cmd_check` and is not a detail: a diagnostic with a non-zero exit
becomes a thing people route around, and this one is worth exactly as much as it
is read.
"""

from __future__ import annotations

__all__ = ["checks", "landing", "record", "report"]
