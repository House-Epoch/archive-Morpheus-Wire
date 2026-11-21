from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from core import vendor_pins


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STORY_ATOM_DIR", raising=False)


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


