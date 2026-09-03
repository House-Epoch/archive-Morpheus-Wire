#!/usr/bin/env python3
"""Bump the vendored story-atom pin in the two places that must agree.

A bump is two edits -- the submodule gitlink and ``vendors/STORY_ATOM_REF`` --
and doing one without the other is the single most repeated mistake against
this vendor. It is easy to miss because the working tree looks right: the
submodule is checked out at the new commit, the code runs locally, and only
``tests/test_story_atom_vendor_pin.py`` (which reads the *committed* gitlink
via ``git ls-tree HEAD``) notices. Before the pin file existed there were four
hand-edited copies and #530 bumped one of them, shipping a stale vendor.

Usage::

    # after landing the vendor change upstream on main
    git -C vendors/story_atom fetch origin main
    git -C vendors/story_atom checkout <sha>
    python scripts/bump_story_atom.py            # stage both edits
    python scripts/bump_story_atom.py --check    # verify only, no writes

Deliberately does not commit: the pin belongs in the commit that consumes it,
with a message explaining what the new vendor changes.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PIN_FILE = REPO_ROOT / "vendors" / "STORY_ATOM_REF"
SUBMODULE = REPO_ROOT / "vendors" / "story_atom"
SHA = re.compile(r"^[0-9a-f]{40}$")


def _git(*args: str, cwd: Path = REPO_ROOT) -> str:
    out = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def _submodule_head() -> str:
    if not (SUBMODULE / "storyatom" / "__init__.py").is_file():
        sys.exit(
            "vendors/story_atom is not checked out.\n"
            "  git submodule update --init vendors/story_atom"
        )
    return _git("rev-parse", "HEAD", cwd=SUBMODULE)


def _committed_gitlink() -> str:
    out = _git("ls-tree", "HEAD", "vendors/story_atom")
    match = re.search(r"\b160000 commit ([0-9a-f]{40})\b", out)
    return match.group(1) if match else ""


def _pin_file_ref() -> str:
    return PIN_FILE.read_text(encoding="utf-8").strip() if PIN_FILE.is_file() else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sha",
        nargs="?",
        default="",
        help="commit to pin; defaults to the submodule's current HEAD",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report agreement without writing or staging",
    )
    args = parser.parse_args()

    head = _submodule_head()
    target = (args.sha or head).strip().lower()
    if not SHA.fullmatch(target):
        sys.exit(f"not a full 40-character sha: {target!r}")

    if args.check:
        pin, gitlink = _pin_file_ref(), _committed_gitlink()
        print(f"  submodule HEAD    : {head}")
        print(f"  committed gitlink : {gitlink or '(none)'}")
        print(f"  STORY_ATOM_REF    : {pin or '(none)'}")
        # The gitlink is read from HEAD, so an unstaged bump reads as drift --
        # which is exactly the failure this script exists to prevent.
        if pin == gitlink == head:
            print("agreed")
            return 0
        print("DISAGREE: run scripts/bump_story_atom.py, then commit both edits")
        return 1

    if target != head:
        print(f"checking out {target} in vendors/story_atom")
        _git("checkout", "-q", target, cwd=SUBMODULE)

    PIN_FILE.write_text(f"{target}\n", encoding="utf-8")
    _git("add", "vendors/story_atom", "vendors/STORY_ATOM_REF")
    print(f"staged pin {target}")
    print("  vendors/STORY_ATOM_REF")
    print("  vendors/story_atom (gitlink)")
    print("\nNext: describe what the new vendor changes in docs/01-architecture/Story Atom Runner.md, then commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
