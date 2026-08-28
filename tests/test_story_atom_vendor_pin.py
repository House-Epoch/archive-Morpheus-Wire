"""The vendored Story Atom commit must be knowable, and drift must be loud.

The runtime image restores Story Atom separately from the app checkout
(``scripts/restore_story_atom.sh``), so the app commit does not imply the vendor
commit. When the two drift, the wire sends the vendor phase names it has never
heard of, the vendor's argparse rejects them with exit 2, and the only evidence
is a truncated ``usage:`` string that names neither side.

Live on 2026-08-04: every trailer ``cut`` and every comic ``pages`` job died
that way, because the image still carried a pre-per-scope Story Atom whose
``PHASE_ORDER`` had neither phase.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

import core.vendor_pins as vendor_pins
from core.vendor_pins import (
    STORY_ATOM_PINNED_REF,
    story_atom_installed_ref,
    story_vendor_status,
    vendor_lineage_summary,
)
from pipeline.ensemble.runner import _vendor_context
from pipeline.storyatom.adapter import StoryAtomRunResult, installed_story_atom_ref


REPO_ROOT = Path(__file__).resolve().parents[1]
RESTORE_SCRIPT = REPO_ROOT / "scripts" / "restore_story_atom.sh"
DOCKERFILE = REPO_ROOT / "Dockerfile"


def recorded_story_atom_ref() -> str:
    """The submodule commit this repo is *written against*, from the gitlink.

    Not the same question as :func:`story_atom_installed_ref`, and the pin check
    needs this one. "Installed" is what is actually on disk — empty when the
    submodule is not checked out, which is CI's normal state: ``actions/checkout``
    does not fetch submodules, and it could not fetch these anyway because
    ``GITHUB_TOKEN`` is scoped to this repository and story-atom is a different
    one.

    Comparing the Dockerfile ARG against the installed ref therefore asserted
    ``sha == ""`` on every CI run, so the guard on the pin that CI is supposed to
    protect had been failing for reasons that had nothing to do with the pin.

    The gitlink is recorded in this repo's own tree, so it is readable wherever
    the repo is checked out at all — which is what makes the three-way agreement
    (Dockerfile ARG, submodule pointer, runtime constant) checkable in CI.
    """
    out = subprocess.run(
        ["git", "ls-tree", "HEAD", f"vendors/{vendor_pins.STORY_SUBMODULE}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    match = re.search(r"\b160000 commit ([0-9a-f]{40})\b", out)
    assert match, f"no story-atom gitlink recorded in HEAD; got {out!r}"
    return match.group(1)


def _result(returncode: int, stderr_tail: str) -> StoryAtomRunResult:
    return StoryAtomRunResult(
        ok=returncode == 0,
        returncode=returncode,
        phases=("cut",),
        sandbox_dir=Path("."),
        project_id="p",
        stderr_tail=stderr_tail,
    )


# --------------------------------------------------------------------------
# Reading the installed ref
# --------------------------------------------------------------------------


def _fake_vendor(tmp_path: Path, monkeypatch, stamp: str | None) -> Path:
    vendor = tmp_path / "vendors" / vendor_pins.STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("", encoding="utf-8")
    if stamp is not None:
        (vendor / vendor_pins.STORY_ATOM_REF_STAMP).write_text(stamp, encoding="utf-8")
    monkeypatch.setattr(vendor_pins, "vendors_root", lambda _app=None: tmp_path / "vendors")
    return vendor


def test_the_stamp_file_is_the_authority(tmp_path: Path, monkeypatch) -> None:
    # The runtime image strips `.git`, so the stamp is all a deployed container
    # has to answer with.
    _fake_vendor(tmp_path, monkeypatch, "a" * 40 + "\n")
    assert story_atom_installed_ref() == "a" * 40


def test_a_junk_stamp_is_not_mistaken_for_a_commit(tmp_path: Path, monkeypatch) -> None:
    _fake_vendor(tmp_path, monkeypatch, "not-a-sha\n")
    assert story_atom_installed_ref() == ""


def test_an_unknowable_ref_is_empty_not_a_crash(tmp_path: Path, monkeypatch) -> None:
    _fake_vendor(tmp_path, monkeypatch, None)
    assert story_atom_installed_ref() == ""


def test_this_checkout_reports_its_own_submodule_commit() -> None:
    # A real submodule keeps a gitlink *file*, not a `.git` directory. Where the
    # submodule is not checked out at all there is no installed ref to read and
    # nothing for this test to say — see `recorded_story_atom_ref` for why that
    # is CI's normal state, and for the check that still runs there.
    if not (REPO_ROOT / "vendors" / vendor_pins.STORY_SUBMODULE / ".git").exists():
        pytest.skip("story-atom submodule is not checked out in this tree")
    ref = story_atom_installed_ref()
    assert re.fullmatch(r"[0-9a-f]{40}", ref), f"expected a commit sha, got {ref!r}"
    # The adapter alias must agree; runner diagnostics go through it.
    assert installed_story_atom_ref() == ref


# --------------------------------------------------------------------------
# Drift must fail the lineage check, not merely be reported
# --------------------------------------------------------------------------


def test_a_vendor_that_disagrees_with_the_pin_fails_lineage(tmp_path: Path, monkeypatch) -> None:
    # The live outage: the image carried e56ba2ee (2026-07-31), four days older
    # than the pin and with neither `cut` nor `pages` in its PHASE_ORDER, while
    # every check reported "story_atom package present".
    _fake_vendor(tmp_path, monkeypatch, "e56ba2eea066d749908d46a27bc54484d698ff6e")
    status = story_vendor_status()
    assert status["pinMatches"] is False
    passed, detail = vendor_lineage_summary()
    assert passed is False
    assert "story_atom drift" in detail
    assert "STORY_ATOM_REF" in detail


def test_a_matching_vendor_reports_aligned(tmp_path: Path, monkeypatch) -> None:
    _fake_vendor(tmp_path, monkeypatch, STORY_ATOM_PINNED_REF)
    status = story_vendor_status()
    assert status["pinMatches"] is True
    assert status["installedRef"] == STORY_ATOM_PINNED_REF


def test_an_unreadable_ref_is_not_reported_as_matching(tmp_path: Path, monkeypatch) -> None:
    # "Unknown" must never be folded into "aligned" -- that is how a stale
    # vendor passed every check it had.
    _fake_vendor(tmp_path, monkeypatch, None)
    assert story_vendor_status()["pinMatches"] is None


# --------------------------------------------------------------------------
# Naming the mismatch in the failure
# --------------------------------------------------------------------------


def test_a_stage_failure_names_the_vendor_commit() -> None:
    assert "story_atom ref " in _vendor_context(_result(1, "boom"))


def test_an_argparse_rejection_is_called_out_as_a_version_mismatch() -> None:
    context = _vendor_context(_result(2, "usage: storyatom run [-h] [--name NAME]"))
    assert "does not know these phases" in context
    assert "STORY_ATOM_REF" in context


def test_an_ordinary_failure_does_not_claim_a_version_mismatch() -> None:
    assert "does not know these phases" not in _vendor_context(_result(1, "traceback"))
    # Exit 2 without a usage block is the vendor's own "key not set" path.
    assert "does not know these phases" not in _vendor_context(
        _result(2, "XAI_API_KEY is not set in .env")
    )


# --------------------------------------------------------------------------
# The restore script must verify, not assume
# --------------------------------------------------------------------------


def test_restore_script_checks_the_ref_not_merely_the_package() -> None:
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    # The original early-exit was `if [ -f .../storyatom/__init__.py ]` alone,
    # which let any stale tree survive every rebuild.
    assert '"${installed_ref}" = "${story_atom_ref}"' in script
    assert ".story_atom_ref" in script


def test_restore_script_fails_rather_than_shipping_an_unpinned_tip() -> None:
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    assert 'if [ "${head_ref}" != "${story_atom_ref}" ]; then' in script
    # The old code only echoed a warning here and shipped the morpheus tip.
    assert re.search(r'expected pin \$\{story_atom_ref\}.*\n\s*exit 1', script)


def test_the_pin_file_matches_the_submodule_gitlink() -> None:
    # The image restores from vendors/STORY_ATOM_REF, not from the submodule,
    # so these drifting apart is the whole failure mode. Two places must agree:
    # the pin file the image and runtime read, and the submodule gitlink this
    # repo is written against. (It used to be four hand-edited copies; #530
    # bumped one of them and shipped a stale vendor.)
    pin_file = REPO_ROOT / vendor_pins.STORY_ATOM_PIN_FILE
    assert pin_file.is_file(), f"{pin_file} must exist"
    file_ref = pin_file.read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"[0-9a-f]{40}", file_ref), f"pin file must hold one full sha, got {file_ref!r}"
    assert file_ref == recorded_story_atom_ref()
    assert file_ref == STORY_ATOM_PINNED_REF


def test_the_dockerfile_and_restore_script_have_no_second_copy_of_the_pin() -> None:
    # A baked default in either place is a second source of truth that can
    # (and did) drift from the file. The ARG must stay empty and the script
    # must read the pin file when the deploy variable is unset.
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    assert re.search(r"^ARG STORY_ATOM_REF=\s*$", dockerfile, re.MULTILINE), (
        "Dockerfile must declare ARG STORY_ATOM_REF with no baked default"
    )
    assert not re.search(r"STORY_ATOM_REF:-[0-9a-f]{40}", script), (
        "restore script must not bake a default sha; it reads vendors/STORY_ATOM_REF"
    )
    assert 'pin_file="/app/vendors/STORY_ATOM_REF"' in script
    # Without a pin from either source the build must fail, not ship a tip.
    assert re.search(r"no Story Atom pin.*\n\s*exit 1", script)


def test_storyatom_modules_compile_on_the_running_interpreter() -> None:
    """Every vendor module must parse -- not just the two that broke before.

    This replaces a guard that banned one literal (``replace(chr(10),``) in
    two named files. That shape only ever catches the break that already
    happened, and the 3.11 f-string SyntaxError came back anyway through a
    different call in a different module.

    Necessarily partial, and worth being honest about why: a 3.12 dev machine
    cannot detect 3.11-only syntax at all. ``ast.parse(feature_version=(3,11))``
    does not help either -- 3.12 changed the f-string *tokenizer*, not the
    grammar, and ``feature_version`` only gates grammar (measured, it accepts
    the offending source). The real guarantee is the build-time gate asserted
    by the next test.
    """
    package = REPO_ROOT / "vendors" / vendor_pins.STORY_SUBMODULE / "storyatom"
    if not package.is_dir():
        pytest.skip("story-atom submodule is not checked out in this tree")
    failures: list[str] = []
    for path in sorted(package.rglob("*.py")):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            failures.append(f"{path.relative_to(package)}:{exc.lineno}: {exc.msg}")
    assert not failures, "vendor modules do not compile:\n  " + "\n  ".join(failures)


def test_restore_script_compiles_the_vendor_with_the_image_interpreter() -> None:
    """The build is the only place the vendor meets 3.11 before production.

    CI checks out no submodule and developers run 3.12, so nothing else ever
    parses the vendor on the interpreter that will import it. Story Atom is
    developed on 3.12 (its own AGENTS.md), which accepts f-string syntax 3.11
    rejects, so a vendor fully green upstream can still SyntaxError at import
    here -- it has, taking down every atom_outline job.

    Both exits must be gated. The early return for "already at the pinned ref"
    is reached by cached layers and by Railway checkouts that did populate the
    submodule, so a vendor can reach production without ever being cloned.
    """
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    assert "verify_story_atom_compiles()" in script, "build-time compile gate is gone"
    assert "compileall" in script, "the gate must actually compile, not just grep"
    # definition + early-exit path + post-clone path
    assert script.count("verify_story_atom_compiles") >= 3, (
        "every exit that leaves a vendor in the image must be gated"
    )


def test_storyatom_keeps_extras_in_presence_not_featured_cast() -> None:
    """The Bauxum Test stills job died on xtr_publisher inside cast_age_state[].

    Extras have no age/wardrobe graph. The consume-only frame worker refuses
    authored gaps, so a supporting body packaged as featured cast blanks the
    prompt and blocks every still. Prefix classification is mechanical.
    """
    vendor_root = REPO_ROOT / "vendors" / vendor_pins.STORY_SUBMODULE
    if not (vendor_root / "storyatom" / "package" / "contracts.py").is_file():
        pytest.skip("story-atom submodule is not checked out in this tree")
    import sys

    path = str(vendor_root.resolve())
    if path not in sys.path:
        sys.path.insert(0, path)
    from storyatom.package.contracts import frame_package, picture_reference_bindings

    frame = {
        "cid": "frame_scene_0001_0002",
        "shot": "medium",
        "angle": "level",
        "composition": "Bowen's fist drives toward the publisher.",
        "cast_age_state": [
            {
                "cast_id": "cast_bowen",
                "age_id": "age_bowen_adult",
                "state_id": "state_bowen_industry_gathering",
                "condition_state_ids": [],
            },
            {
                "cast_id": "xtr_publisher",
                "age_id": "",
                "state_id": "",
                "condition_state_ids": [],
            },
        ],
        "presence": [{"xtr_id": "xtr_publisher", "band": "adult", "state": ""}],
    }
    bindings = picture_reference_bindings(frame)
    assert [row["cast_id"] for row in bindings["cast"]] == ["cast_bowen"]
    assert bindings["presence"] == ["xtr_publisher"]
    found = frame_package([frame])
    assert found.packages[0]["provider_ready"] is True
    assert found.packages[0]["prompt"]
    assert found.gaps == []


def test_video_agents_refuse_on_screen_text() -> None:
    """The pin must carry the no-overlay clause on every video thinking file.

    The clip preset forbids burned-in type at the provider boundary. That is
    not enough if the motion agent is still allowed to write ``during dlg_``
    timestamps as if they belong in the picture. Production clones the pin,
    so a bump that drops this section ships the leak again.
    """
    prompts = (
        REPO_ROOT
        / "vendors"
        / vendor_pins.STORY_SUBMODULE
        / "agent_prompts"
        / "agents"
    )
    if not (prompts / "video_motion_agent" / "3_thinking.md").is_file():
        pytest.skip("story-atom submodule is not checked out in this tree")
    for agent in (
        "clip_planner_agent",
        "video_acting_agent",
        "video_motion_agent",
    ):
        thinking = (prompts / agent / "3_thinking.md").read_text(encoding="utf-8")
        role = (prompts / agent / "1_role.md").read_text(encoding="utf-8")
        combined = f"{role}\n{thinking}".lower()
        assert "timestamp" in combined, agent
        # Planner kept the original heading. Motion and Acting #3dfd617
        # moved the no-overlay rule into role text or a labels rewrite.
        has_heading = "Nothing you author is on-screen text" in thinking
        has_motion_rewrite = (
            "timestamps as visible content" in thinking
            or "mistaken for visible labels" in thinking
        )
        has_role_firewall = (
            "never on-screen content" in role.lower()
            or "scheduling metadata is never on-screen" in role.lower()
        )
        assert has_heading or has_motion_rewrite or has_role_firewall, agent
    planner = (prompts / "clip_planner_agent" / "3_thinking.md").read_text(encoding="utf-8")
    planner_role = (prompts / "clip_planner_agent" / "1_role.md").read_text(encoding="utf-8")
    assert "scheduling metadata is never on-screen" in planner_role.lower()
    emit = (prompts / "clip_planner_agent" / "2_emit.md").read_text(encoding="utf-8")
    assert "cast_state" in emit
    assert "location_reference" in emit
    assert "exactly one frame" in planner.lower()
    assert "exactly one" in emit.lower() and "frame" in emit.lower()
    acting_role = (prompts / "video_acting_agent" / "1_role.md").read_text(encoding="utf-8")
    assert "never on-screen content" in acting_role.lower()
    motion_role = (prompts / "video_motion_agent" / "1_role.md").read_text(encoding="utf-8")
    assert "scheduling metadata is never on-screen" in motion_role.lower()
