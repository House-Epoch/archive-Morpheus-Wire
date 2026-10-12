"""The reading surface, and the `check` command that prints it.

What is worth testing here is not that a string was produced. It is the handful
of properties that decide whether the page is worth reading:

  * the headline names a FIRST CAUSE, not the loudest fault
  * the work list groups by `fix_class`, because that is how the work is done
  * EMITTED and ACCEPTED both appear, because their difference is the tool
  * what is clean is named, and is not confused with what nobody looked at
  * the page renders identically from a `Record` and from the JSON it was saved
    as, because `--history` only ever has the second
  * `check` exits zero. Every time, including when it cannot do its job.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from storyatom import cli
from storyatom.config import Config
from storyatom.diagnose import record as R
from storyatom.diagnose import report
from storyatom.diagnose.checks import Finding
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject


def _finding(**kw) -> Finding:
    base = dict(
        agent="cast_agent", check="envelope_cid_key", wave="2",
        what="the node's id is under `vw_id`", offending="vw_id",
        where="agents/wave_2/cast_agent/main.p1.output.json · nodes[0].vw_id",
        count=1, costs="the node is never written",
        prompt="agent_prompts/roles/cast_agent.md — '## What you emit'",
        fix_class="prompt_wording",
    )
    base.update(kw)
    return Finding(**base)


class HeadlineTest(unittest.TestCase):
    def test_the_headline_is_the_first_cause_not_the_loudest_fault(self) -> None:
        """A wave-7 lens patching around a hole is a symptom of the hole."""
        cause = R.Recorded(
            finding=_finding(agent="frame_agent", wave="6", count=3,
                             check="identity_instance_collision")
        )
        louder = R.Recorded(
            finding=_finding(agent="sfx_agent", wave="7", count=900,
                             check="patch_target_missing"),
            cause=R.CAUSE_CONSEQUENCE,
            because=(cause.key,),
        )
        record = R.Record(findings=(louder, cause))
        lines = report.headline(report.Reading.of(record))
        self.assertIn("frame_agent", lines[1])
        self.assertNotIn("sfx_agent", lines[1])
        # And it says what the consequence cost, without promoting it.
        self.assertTrue(any("sfx_agent" in line for line in lines[2:]))

    def test_a_record_with_no_finding_says_how_many_agents_it_looked_at(self) -> None:
        record = R.Record(seen=(R.Seen("cast_agent", "2", calls=1, emitted=4, accepted=4),))
        text = "\n".join(report.headline(report.Reading.of(record)))
        self.assertIn("No finding", text)
        self.assertIn("1 agent", text)


class SeverityTest(unittest.TestCase):
    def test_every_check_in_checks_is_classified(self) -> None:
        """A check that fell through would sort beside a re-emitted tag.

        Derived from `checks`'s own source rather than listed here, so a check
        added there and forgotten here fails on the next run instead of quietly
        landing in the default. A check-name constant is one `checks.py` assigns
        at module level whose value is its own name in lower case — read off the
        file, so a name merely imported into that namespace is not mistaken for
        one it declares.
        """
        import ast

        from storyatom.diagnose import checks

        tree = ast.parse(Path(checks.__file__).read_text(encoding="utf-8"))
        declared = {
            node.value.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == node.value.value.upper()
        }
        self.assertTrue(declared, "no check names were found to classify")
        self.assertEqual(declared - set(report._SEVERITY), set())
        self.assertEqual(set(report._SEVERITY) - declared, set())

    def test_a_check_it_has_never_heard_of_still_prints(self) -> None:
        record = R.Record(findings=(R.Recorded(finding=_finding(check="invented_check")),))
        text = report.render(record)
        self.assertIn("invented_check", text)


class WorkListTest(unittest.TestCase):
    def test_findings_are_grouped_by_fix_class_then_by_prompt(self) -> None:
        record = R.Record(
            findings=(
                R.Recorded(finding=_finding(agent="cast_agent", fix_class="schema_gap")),
                R.Recorded(finding=_finding(agent="prop_agent", wave="2",
                                            fix_class="prompt_wording",
                                            prompt="agent_prompts/roles/prop_agent.md — '## Your job'")),
                R.Recorded(finding=_finding(agent="lore_agent", wave="2",
                                            check="tags_illegal_value",
                                            fix_class="prompt_wording",
                                            prompt="agent_prompts/roles/prop_agent.md — '## Your job'")),
            )
        )
        text = "\n".join(report.work_list(report.Reading.of(record)))
        # prompt_wording comes first because FIX_CLASSES orders it first, and the
        # two findings that share a prompt sit under one pointer.
        self.assertLess(text.index("PROMPT_WORDING"), text.index("SCHEMA_GAP"))
        self.assertEqual(text.count("agent_prompts/roles/prop_agent.md"), 1)
        self.assertIn("prop_agent", text)
        self.assertIn("lore_agent", text)

    def test_every_finding_carries_its_prompt_count_and_an_example(self) -> None:
        record = R.Record(findings=(R.Recorded(finding=_finding(count=39)),))
        text = "\n".join(report.work_list(report.Reading.of(record)))
        self.assertIn("x39", text)
        self.assertIn("agent_prompts/roles/cast_agent.md", text)
        self.assertIn("vw_id", text)


class AgentTableTest(unittest.TestCase):
    def test_the_gap_between_emitted_and_accepted_is_on_the_page(self) -> None:
        """212 emitted and 70 accepted is the sentence that says everything."""
        record = R.Record(
            seen=(R.Seen("frame_agent", "6", calls=14, emitted=212, accepted=70),),
            findings=(R.Recorded(finding=_finding(agent="frame_agent", wave="6")),),
        )
        text = "\n".join(report.agent_table(report.Reading.of(record)))
        self.assertIn("212", text)
        self.assertIn("70", text)
        self.assertIn("-142", text)
        self.assertIn("142 lost", text)

    def test_nothing_accepted_anywhere_is_reported_as_unmeasurable(self) -> None:
        """A record cannot tell total rejection from a missing write list."""
        record = R.Record(seen=(R.Seen("cast_agent", "2", calls=1, emitted=9, accepted=0),))
        text = "\n".join(report.agent_table(report.Reading.of(record)))
        self.assertIn("Not one accepted id anywhere", text)
        self.assertNotIn("9 lost with nothing reporting it", text)

    def test_a_count_nobody_took_is_a_question_mark_and_not_a_nought(self) -> None:
        record = {"seen": [{"agent": "cast_agent", "wave": "2"}]}
        text = "\n".join(report.agent_table(report.Reading.of(record)))
        self.assertIn("?", text)


class CleanTest(unittest.TestCase):
    def test_clean_and_unobserved_are_two_different_answers(self) -> None:
        record = R.Record(
            seen=(
                R.Seen("cast_agent", "2", calls=1, emitted=4, accepted=4),
                R.Seen("prop_agent", "2", calls=1, emitted=2, accepted=2),
            ),
            findings=(R.Recorded(finding=_finding(agent="prop_agent")),),
        )
        text = "\n".join(report.clean_section(report.Reading.of(record)))
        self.assertIn("cast_agent", text)
        self.assertIn("Not clean — unread", text)
        # frame_agent left no artifacts. It is unread, never clean.
        head, _, tail = text.partition("Not clean — unread")
        self.assertNotIn("frame_agent", head)
        self.assertIn("frame_agent", tail)

    def test_narrowing_does_not_report_the_filter_as_a_fault(self) -> None:
        """`--agent X` must not call the other twenty-nine agents unobserved."""
        record = R.Record(
            seen=(
                R.Seen("cast_agent", "2", calls=1, emitted=4, accepted=4),
                R.Seen("prop_agent", "2", calls=1, emitted=2, accepted=2),
            )
        )
        text = report.render(record, agent="cast_agent")
        self.assertNotIn("prop_agent", text.split("Not clean — unread")[-1])


class CoverageTest(unittest.TestCase):
    def test_a_wave_with_no_extent_lens_claims_no_coverage(self) -> None:
        record = R.Record(seen=(R.Seen("frame_agent", "6", calls=1, emitted=5, accepted=5),))
        text = "\n".join(report.coverage_section(report.Reading.of(record)))
        self.assertIn("no extent lens at this wave", text)

    def test_unclaimed_rows_are_quoted_from_the_finding_not_recomputed(self) -> None:
        record = R.Record(
            observed=R.Observed(total_rows=1840),
            seen=(R.Seen("beat_agent", "5", calls=2, emitted=20, accepted=20),),
            findings=(
                R.Recorded(
                    finding=_finding(
                        agent="beat_agent", wave="5", count=640,
                        check="coverage_unclaimed_rows",
                    )
                ),
            ),
        )
        rows = report.derived_coverage(report.Reading.of(record))
        self.assertEqual(rows[0]["unclaimed_rows"], 640)
        self.assertEqual(rows[0]["total_rows"], 1840)


class SavedFormTest(unittest.TestCase):
    def test_the_page_is_the_same_from_a_record_and_from_its_json(self) -> None:
        """`--history` only ever has the document, never the object."""
        record = R.Record(
            observed=R.Observed(project="p", run="r", total_rows=100),
            seen=(R.Seen("cast_agent", "2", calls=1, emitted=4, accepted=3),),
            findings=(R.Recorded(finding=_finding()),),
            observed_at="2026-01-01T00:00:00Z",
        )
        document = record.to_dict()
        self.assertEqual(report.render(record), report.render(document))
        self.assertEqual(report.render(record), report.render(R.Record.from_dict(document)))

    def test_a_finding_keeps_the_key_the_record_matched_it_on(self) -> None:
        """One spelling of a finding's identity, so the two views agree."""
        finding = _finding()
        item = report.Item.of(R.Recorded(finding=finding))
        self.assertEqual(item.key, R.finding_key(finding))


class HistoryAndDeltaTest(unittest.TestCase):
    def test_history_is_one_line_per_observation_with_the_prompt_hash(self) -> None:
        made = [
            R.Record(observed=R.Observed(run="a", prompt_hash="1111aaaa2222"),
                     observed_at="2026-01-01T00:00:00Z"),
            R.Record(observed=R.Observed(run="b", prompt_hash="3333bbbb4444"),
                     observed_at="2026-01-02T00:00:00Z"),
        ]
        lines = report.render_history(made).splitlines()
        self.assertEqual(len(lines), 3)          # a header and two rows
        self.assertIn("1111aaaa", lines[1])
        self.assertIn("3333bbbb", lines[2])

    def test_a_delta_says_whether_it_is_like_for_like_before_it_says_anything_else(self) -> None:
        before = R.Record(observed=R.Observed(project="p", scope="comic"))
        after = R.Record(observed=R.Observed(project="p", scope="trailer"))
        text = report.render_delta(R.compare(before, after))
        self.assertIn("NOT LIKE FOR LIKE", text)
        self.assertLess(text.index("NOT LIKE FOR LIKE"), text.index("WHAT MOVED"))

    def test_a_count_that_fell_reads_as_one_number_falling(self) -> None:
        finding = _finding(count=142, check="identity_instance_collision")
        before = R.Record(observed=R.Observed(project="p"),
                          findings=(R.Recorded(finding=finding),))
        after = R.Record(observed=R.Observed(project="p"),
                         findings=(R.Recorded(finding=replace(finding, count=3)),))
        text = report.render_delta(R.compare(before, after))
        self.assertIn("142 → 3", text)


class CheckCommandTest(unittest.TestCase):
    """`check` against a real sandbox. No provider, no store, no network."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.cfg = replace(_config(), sandbox_root=self.root)
        self.project = SandboxProject.create(
            self.root, "Blue Door", creative_freedom="balanced", scope="comic"
        )

    def _write(self, wave: str, agent: str, name: str, body: dict) -> None:
        directory = self.project.root / P.agent_dir(wave, agent)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.output.json").write_text(
            json.dumps(body), encoding="utf-8"
        )
        (directory / f"{name}.usage.json").write_text(
            json.dumps(
                {
                    "agent": agent,
                    "finish_reason": "stop",
                    "writes": [
                        row["cid"] for row in body.get("nodes") or [] if "cid" in row
                    ],
                }
            ),
            encoding="utf-8",
        )

    def _run(self, **kw) -> tuple[int, str]:
        args = _Args(project_id=self.project.project_id, **kw)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            code = cli.cmd_check(self.cfg, args)
        return code, buffer.getvalue()

    def test_it_reads_a_sandbox_records_the_observation_and_exits_zero(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren", "name": "Ren"}], "has_more": False})
        code, text = self._run()
        self.assertEqual(code, 0)
        self.assertIn("HEADLINE", text)
        self.assertIn("PER AGENT", text)
        self.assertIn("recorded", text)
        self.assertTrue(list((self.project.root / R.DIAGNOSE_DIR).glob("*.json")))

    def test_a_narrowed_page_is_a_read_and_records_nothing(self) -> None:
        """Otherwise a glance at one agent fills the history that shows the loop."""
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren"}], "has_more": False})
        self._run()
        before = len(R.history(self.project.root))
        code, _ = self._run(agent="cast_agent")
        self.assertEqual(code, 0)
        self.assertEqual(len(R.history(self.project.root)), before)

    def test_an_agent_that_keyed_its_ids_wrongly_is_on_the_page(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"vw_id": "cast_ren"}], "has_more": False})
        _, text = self._run()
        self.assertIn("envelope_cid_key", text)
        self.assertIn("agent_prompts/roles/cast_agent.md", text)

    def test_json_is_the_same_data_the_page_renders(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren"}], "has_more": False})
        code, text = self._run(json=True)
        self.assertEqual(code, 0)
        document = json.loads(text)
        self.assertEqual(document["project"], self.project.project_id)
        self.assertIn("findings", document)
        self.assertIn("agents", document)

    def test_compare_on_a_first_observation_says_so_rather_than_failing(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren"}], "has_more": False})
        code, text = self._run(compare=True)
        self.assertEqual(code, 0)
        self.assertIn("first observation", text)

    def test_history_records_nothing_new(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren"}], "has_more": False})
        self._run()
        before = len(R.history(self.project.root))
        code, _ = self._run(history=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(R.history(self.project.root)), before)

    def test_it_exits_zero_on_a_project_that_does_not_exist(self) -> None:
        args = _Args(project_id="no-such-project")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            self.assertEqual(cli.cmd_check(self.cfg, args), 0)

    def test_it_exits_zero_when_the_observation_itself_raises(self) -> None:
        """A diagnostic that can fail is the defect it was written to find."""
        import storyatom.diagnose.record as module

        original = module.observe
        module.observe = _explode
        self.addCleanup(setattr, module, "observe", original)
        code, text = self._run()
        self.assertEqual(code, 0)
        self.assertIn("could not complete", text)

    def test_it_never_writes_outside_the_diagnose_directory(self) -> None:
        self._write("2", "cast_agent", "main.p1",
                    {"nodes": [{"cid": "cast_ren"}], "has_more": False})
        artifact = self.project.root / P.agent_dir("2", "cast_agent") / "main.p1.output.json"
        before = artifact.read_bytes()
        self._run()
        self.assertEqual(artifact.read_bytes(), before)
        self.assertFalse((self.project.root / P.STORE_DB).exists())


def _explode(*a, **kw):
    raise RuntimeError("the artifacts moved under it")


class _Args:
    def __init__(self, **kw) -> None:
        self.project_id = ""
        self.agent = None
        self.wave = None
        self.compare = False
        self.history = False
        self.json = False
        self.__dict__.update(kw)


def _config() -> Config:
    from storyatom.config import load_config

    return load_config()


if __name__ == "__main__":
    unittest.main()
