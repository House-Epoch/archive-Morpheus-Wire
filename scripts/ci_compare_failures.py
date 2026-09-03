"""Fail CI when pytest reports a failure outside the recorded baseline."""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _case_id(testcase: ET.Element, *, repo_root: Path) -> str:
    """Return a stable pytest-style node id from an xUnit testcase."""
    classname = str(testcase.get("classname") or "").strip()
    name = str(testcase.get("name") or "").strip() or "<unnamed>"
    parts = [part for part in classname.split(".") if part]
    module_length = 0
    for index in range(1, len(parts) + 1):
        candidate = repo_root.joinpath(*parts[:index]).with_suffix(".py")
        if candidate.is_file():
            module_length = index
    if module_length:
        node = "/".join(parts[:module_length]) + ".py"
        qualifiers = parts[module_length:]
        return "::".join([node, *qualifiers, name])
    return "::".join(filter(None, (classname, name)))


def failed_node_ids(junit_xml: Path, *, repo_root: Path) -> set[str]:
    root = ET.parse(junit_xml).getroot()
    return {
        _case_id(case, repo_root=repo_root)
        for case in root.iter("testcase")
        if case.find("failure") is not None or case.find("error") is not None
    }


def read_baseline(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junitxml", required=True, type=Path)
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path("tests/baseline_failures.txt"),
        help="Missing baseline means the accepted failure set is empty.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    current = failed_node_ids(args.junitxml, repo_root=repo_root)
    baseline = read_baseline(args.baseline)
    unexpected = current - baseline
    resolved = baseline - current

    if resolved:
        print("Resolved baseline failures:")
        for node_id in sorted(resolved):
            print(f"  - {node_id}")
    if unexpected:
        print("Unexpected pytest failures:", file=sys.stderr)
        for node_id in sorted(unexpected):
            print(f"  - {node_id}", file=sys.stderr)
        return 1
    print(f"pytest failure comparison clean: {len(current)} current, {len(baseline)} baseline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
