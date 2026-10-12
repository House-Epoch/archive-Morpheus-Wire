"""`python -m storyatom` — the CLI's entry point.

Kept to a delegation so that the module which owns the argument parser is the
module a reader opens, and so that importing `storyatom.cli` for its functions
never runs anything.
"""

from __future__ import annotations

from storyatom.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
