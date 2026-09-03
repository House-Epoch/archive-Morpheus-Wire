from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.ci_compare_failures import _case_id, failed_node_ids, read_baseline


def test_failure_comparison_reports_pytest_node_ids(tmp_path: Path) -> None:
    module = tmp_path / "tests" / "test_sample.py"
    module.parent.mkdir()
    module.write_text("", encoding="utf-8")
    case = ET.fromstring(
        '<testcase classname="tests.test_sample.TestThing" name="test_breaks[value]" />'
    )
    assert _case_id(case, repo_root=tmp_path) == (
        "tests/test_sample.py::TestThing::test_breaks[value]"
    )


def test_failure_comparison_reads_only_failed_and_errored_cases(tmp_path: Path) -> None:
    xml_path = tmp_path / "report.xml"
    xml_path.write_text(
        """<testsuites><testsuite>
        <testcase classname="suite.one" name="passes" />
        <testcase classname="suite.one" name="fails"><failure /></testcase>
        <testcase classname="suite.two" name="errors"><error /></testcase>
        <testcase classname="suite.two" name="skips"><skipped /></testcase>
        </testsuite></testsuites>""",
        encoding="utf-8",
    )
    assert failed_node_ids(xml_path, repo_root=tmp_path) == {
        "suite.one::fails",
        "suite.two::errors",
    }


def test_missing_or_commented_baseline_is_an_empty_set(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.txt"
    assert read_baseline(baseline) == set()
    baseline.write_text("# zero accepted failures\n\n", encoding="utf-8")
    assert read_baseline(baseline) == set()
