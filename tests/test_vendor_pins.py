from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from core import vendor_pins


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _fake_submodule_git(submodule: Path, commit: str, *, packed: bool = False) -> None:
    gitdir = submodule.parent.parent / ".git" / "modules" / submodule.name
    _write(submodule / ".git", f"gitdir: ../../.git/modules/{submodule.name}\n".encode())
    if packed:
        _write(gitdir / "HEAD", b"ref: refs/heads/morpheus\n")
        _write(gitdir / "packed-refs", f"# pack-refs\n{commit} refs/heads/morpheus\n".encode())
    else:
        _write(gitdir / "HEAD", commit.encode() + b"\n")


def _fake_app(tmp_path: Path, *, commit: str = "a" * 40) -> Path:
    app = tmp_path / "app"
    registry = b'{"version": "3.8.0"}\n'
    build = b"BUILD PROMPT\n"
    acts = b"ACTS PROMPT\n"
    for rel, data in (
        ("pipeline/spatial/spatiallang/spec/spatiallang-core.registry.json", registry),
        ("pipeline/spatial/spatiallang/generated/prompts/spatiallang-build.prompt.txt", build),
        ("pipeline/spatial/spatiallang/generated/prompts/spatiallang-acts.prompt.txt", acts),
        ("agent_prompts/spatial3d/BUILD.prompt.txt", build),
        ("agent_prompts/spatial3d/ACTS.prompt.txt", acts),
    ):
        _write(app / rel, data)
    _write(
        app / "pipeline/spatial/spatiallang/VENDOR.md",
        (
            "# SpatialLang vendor pin\n\n"
            f"- Source commit: `{commit}`\n"
            "- Design/profile version: `3.8.0`\n"
            "- Wire revision: `0.1.1`\n"
            f"- Registry SHA-256: `{_sha(registry)}`\n"
            f"- BUILD prompt SHA-256: `{_sha(build)}`\n"
            f"- ACTS prompt SHA-256: `{_sha(acts)}`\n"
        ).encode(),
    )
    spatial = app / "vendors" / "spatial_lang"
    for rel, data in (
        ("spec/spatiallang-core.registry.json", registry),
        ("generated/prompts/spatiallang-build.prompt.txt", build),
        ("generated/prompts/spatiallang-acts.prompt.txt", acts),
    ):
        _write(spatial / rel, data)
    _fake_submodule_git(spatial, commit)
    story = app / "vendors" / "story_atom"
    _write(story / "storyatom" / "__init__.py", b"")
    for rel in (
        "agent_prompts/agents/cast_agent/1_role.md",
        "agent_prompts/agents/cast_agent/2_emit.md",
        "agent_prompts/agents/cast_agent/3_thinking.md",
        "agent_prompts/shared_context/scope/comic.md",
        "agent_prompts/shared_context/scope/short_film.md",
        "agent_prompts/shared_context/scope/feature_length.md",
        "agent_prompts/shared_context/scope/trailer.md",
        "agent_prompts/shared_context/creative_freedom/strict.md",
        "agent_prompts/shared_context/creative_freedom/balanced.md",
        "agent_prompts/shared_context/creative_freedom/creative.md",
    ):
        _write(story / rel, b"# p2\n")
    # A "consistent tree" now means the story_atom checkout is at the pin the
    # repo is written against, the same way spatial_lang must match its
    # manifest commit. An arbitrary sha here is drift, and drift must fail.
    _fake_submodule_git(story, vendor_pins.STORY_ATOM_PINNED_REF, packed=True)
    return app


def test_lf_sha256_is_crlf_invariant(tmp_path: Path) -> None:
    lf = tmp_path / "lf.txt"
    crlf = tmp_path / "crlf.txt"
    lf.write_bytes(b"one\ntwo\n")
    crlf.write_bytes(b"one\r\ntwo\r\n")
    assert vendor_pins.lf_sha256(lf) == vendor_pins.lf_sha256(crlf) == _sha(b"one\ntwo\n")


def test_read_submodule_head_resolves_detached_loose_and_packed(tmp_path: Path) -> None:
    detached = tmp_path / "repo" / "vendors" / "detached"
    _fake_submodule_git(detached, "c" * 40)
    assert vendor_pins.read_submodule_head(detached) == "c" * 40

    packed = tmp_path / "repo" / "vendors" / "packed"
    _fake_submodule_git(packed, "d" * 40, packed=True)
    assert vendor_pins.read_submodule_head(packed) == "d" * 40

    loose = tmp_path / "repo" / "vendors" / "loose"
    gitdir = loose.parent.parent / ".git" / "modules" / "loose"
    _write(loose / ".git", b"gitdir: ../../.git/modules/loose\n")
    _write(gitdir / "HEAD", b"ref: refs/heads/morpheus\n")
    _write(gitdir / "refs" / "heads" / "morpheus", b"e" * 40 + b"\n")
    assert vendor_pins.read_submodule_head(loose) == "e" * 40

    assert vendor_pins.read_submodule_head(tmp_path / "missing") == ""


def test_vendor_status_aligned_on_consistent_tree(tmp_path: Path) -> None:
    app = _fake_app(tmp_path)
    status = vendor_pins.vendor_status(app)

    spatial = status["spatialLang"]
    assert spatial["initialized"] is True
    assert spatial["pinMatchesManifest"] is True
    assert spatial["artifactsAligned"] is True
    assert all(item["aligned"] for item in spatial["artifacts"])

    story = status["storyAtom"]
    assert story["initialized"] is True
    assert story["head"] == vendor_pins.STORY_ATOM_PINNED_REF
    assert story["pinMatches"] is True
    assert story["packagePresent"] is True

    passed, detail = vendor_pins.vendor_lineage_summary(app)
    assert passed is True
    assert "aligned" in detail and "story_atom" in detail


def test_vendor_status_detects_registry_drift_and_pin_mismatch(tmp_path: Path) -> None:
    app = _fake_app(tmp_path)
    _write(
        app / "vendors/spatial_lang/spec/spatiallang-core.registry.json",
        b'{"version": "9.9.9"}\n',
    )
    status = vendor_pins.spatial_vendor_status(app)
    assert status["artifactsAligned"] is False
    drifted = {item["name"] for item in status["artifacts"] if not item["aligned"]}
    assert drifted == {"registry"}

    passed, detail = vendor_pins.vendor_lineage_summary(app)
    assert passed is False
    assert "drift" in detail and "registry" in detail

    gitdir = app / ".git" / "modules" / "spatial_lang"
    _write(gitdir / "HEAD", b"f" * 40 + b"\n")
    assert vendor_pins.spatial_vendor_status(app)["pinMatchesManifest"] is False


def test_prompt_copy_divergence_fails_alignment(tmp_path: Path) -> None:
    app = _fake_app(tmp_path)
    _write(app / "agent_prompts/spatial3d/ACTS.prompt.txt", b"hand edited\n")
    status = vendor_pins.spatial_vendor_status(app)
    assert status["artifactsAligned"] is False
    acts = next(item for item in status["artifacts"] if item["name"] == "acts_prompt")
    assert acts["promptCopyMatchesInline"] is False


def test_uninitialized_vendors_pass_lineage_with_note(tmp_path: Path) -> None:
    app = _fake_app(tmp_path)
    import shutil

    shutil.rmtree(app / "vendors")
    status = vendor_pins.vendor_status(app)
    assert status["spatialLang"]["initialized"] is False
    assert status["spatialLang"]["pinMatchesManifest"] is None
    assert status["spatialLang"]["artifactsAligned"] is True
    assert status["storyAtom"]["initialized"] is False

    passed, detail = vendor_pins.vendor_lineage_summary(app)
    assert passed is True
    assert "not initialized" in detail


def test_uninitialized_vendors_still_catch_prompt_copy_drift(tmp_path: Path) -> None:
    app = _fake_app(tmp_path)
    import shutil

    shutil.rmtree(app / "vendors")
    _write(app / "agent_prompts/spatial3d/BUILD.prompt.txt", b"hand edited\n")

    passed, detail = vendor_pins.vendor_lineage_summary(app)
    assert passed is False
    assert "build_prompt" in detail


def test_real_checkout_pin_is_aligned() -> None:
    """The committed checkout must satisfy its own vendor pin invariant."""
    status = vendor_pins.vendor_status()
    spatial = status["spatialLang"]
    assert all(item["inlineMatchesManifest"] for item in spatial["artifacts"]), [
        {key: item[key] for key in ("name", "inlineSha256", "manifestSha256")}
        for item in spatial["artifacts"]
    ]
    if not spatial["initialized"]:
        pytest.skip("vendors/spatial_lang submodule not initialized in this checkout")
    assert spatial["pinMatchesManifest"] is True, (
        spatial["head"],
        spatial["manifestCommit"],
    )
    assert spatial["artifactsAligned"] is True
