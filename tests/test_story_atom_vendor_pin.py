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
from pathlib import Path

import pipeline.storyatom.adapter as adapter
from pipeline.ensemble.runner import _vendor_context
from pipeline.storyatom.adapter import StoryAtomRunResult, installed_story_atom_ref


REPO_ROOT = Path(__file__).resolve().parents[1]
RESTORE_SCRIPT = REPO_ROOT / "scripts" / "restore_story_atom.sh"
DOCKERFILE = REPO_ROOT / "Dockerfile"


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


def test_the_stamp_file_is_the_authority(tmp_path: Path, monkeypatch) -> None:
    # The runtime image strips `.git`, so the stamp is all a deployed container
    # has. It must win even when something else is readable.
    vendor = tmp_path / "vendors" / adapter.STORY_SUBMODULE
    vendor.mkdir(parents=True)
    (vendor / ".story_atom_ref").write_text("abc123\n", encoding="utf-8")
    installed_story_atom_ref.cache_clear()
    monkeypatch.setattr(adapter, "vendors_root", lambda _app=None: tmp_path / "vendors")
    try:
        assert installed_story_atom_ref() == "abc123"
    finally:
        installed_story_atom_ref.cache_clear()


def test_an_unknowable_ref_is_empty_not_a_crash(tmp_path: Path, monkeypatch) -> None:
    vendor = tmp_path / "vendors" / adapter.STORY_SUBMODULE
    vendor.mkdir(parents=True)
    installed_story_atom_ref.cache_clear()
    monkeypatch.setattr(adapter, "vendors_root", lambda _app=None: tmp_path / "vendors")
    try:
        assert installed_story_atom_ref() == ""
    finally:
        installed_story_atom_ref.cache_clear()


def test_this_checkout_reports_its_own_submodule_commit() -> None:
    # A real submodule keeps a gitlink *file*, not a `.git` directory; reading
    # `.git/HEAD` returned "" here and made the diagnostic useless.
    installed_story_atom_ref.cache_clear()
    try:
        ref = installed_story_atom_ref()
    finally:
        installed_story_atom_ref.cache_clear()
    assert re.fullmatch(r"[0-9a-f]{40}", ref), f"expected a commit sha, got {ref!r}"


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


def test_the_dockerfile_pin_matches_the_submodule() -> None:
    # The image restores from STORY_ATOM_REF, not from the submodule, so these
    # two drifting is the whole failure mode.
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    match = re.search(r"ARG STORY_ATOM_REF=([0-9a-f]{40})", dockerfile)
    assert match, "Dockerfile must pin STORY_ATOM_REF to a full sha"
    installed_story_atom_ref.cache_clear()
    try:
        assert match.group(1) == installed_story_atom_ref()
    finally:
        installed_story_atom_ref.cache_clear()


def test_the_restore_script_default_matches_the_dockerfile_pin() -> None:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    docker_ref = re.search(r"ARG STORY_ATOM_REF=([0-9a-f]{40})", dockerfile)
    script_ref = re.search(r'story_atom_ref="\$\{STORY_ATOM_REF:-([0-9a-f]{40})\}"', script)
    assert docker_ref and script_ref
    assert docker_ref.group(1) == script_ref.group(1)
