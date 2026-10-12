"""Vendor submodule pin verification (filesystem-only).

``vendors/`` holds git submodules that track a dedicated ``morpheus`` branch
on each upstream repository (see ``.gitmodules`` and ``docs/01-architecture/Story Atom Runner.md``).
Runtime code never imports from ``vendors/``: story-atom supplies
the directing shape encoded natively in ``pipeline/ensemble/spec.py``. The
submodules exist so vendor code pins and updates independently in git, and so
the terminal testbed can prove the runtime boundary matches the pinned vendor
commit.

Every probe here is a pure filesystem read — no git subprocess, no network —
so the checks remain valid for offline unit tests that block all
outbound sockets.

Hash rule: pinned artifacts are compared with CRLF folded to LF so results
are invariant to ``core.autocrlf`` checkouts on Windows. The recorded values
equal SHA-256 over the git blob content of the text files.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

STORY_SUBMODULE = "story_atom"

# The Story Atom commit this checkout is written against (Story Atom main).
# story_atom had
# no equivalent, so nothing at runtime could tell a correct vendor from a
# stale one.
#
# That gap cost four days: a deploy variable pinned the image to a Story Atom
# from before the per-scope pipelines existed, so every trailer `cut` and comic
# `pages` job died on an argparse usage string while the repo, the submodule and
# the Dockerfile all agreed on a vendor that had them.
#
# The pin then drifted a second time (2026-08-19, #530) when a bump moved the
# submodule gitlink but not the Dockerfile ARG, this constant, or the restore
# script default -- four hand-edited copies of one sha. There is now exactly
# one authored copy, ``vendors/STORY_ATOM_REF``; the Dockerfile leaves its ARG
# empty and ``scripts/restore_story_atom.sh`` reads the same file, so the only
# thing left to keep in step is that file and the submodule gitlink, which
# ``tests/test_story_atom_vendor_pin.py`` enforces.
STORY_ATOM_PIN_FILE = "vendors/STORY_ATOM_REF"
_REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_story_atom_pin_file(repo_root: Path = _REPO_ROOT) -> str:
    path = repo_root / STORY_ATOM_PIN_FILE
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:  # pragma: no cover - a checkout without the pin is broken
        raise RuntimeError(
            f"Story Atom pin file {path} is unreadable; the repo checkout is incomplete"
        ) from exc
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise RuntimeError(
            f"Story Atom pin file {path} must hold one full 40-hex commit sha, got {value!r}"
        )
    return value


STORY_ATOM_PINNED_REF = _read_story_atom_pin_file()

# Written by scripts/restore_story_atom.sh, which strips .git from the runtime
# image; in a container it is the only record of what was installed.
STORY_ATOM_REF_STAMP = ".story_atom_ref"

_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

# manifest key -> (path relative to the app dir, path inside the submodule)


def default_app_dir() -> Path:
    """Application root: env override first, else this repo checkout."""
    return Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()


def vendors_root(app_dir: Path | None = None) -> Path:
    override = os.getenv("MORPHEUSWIRE_VENDORS_ROOT")
    if override:
        return Path(override).resolve()
    base = Path(app_dir) if app_dir is not None else default_app_dir()
    return base / "vendors"


def lf_sha256(path: Path) -> str:
    """SHA-256 of *path* with CRLF folded to LF (git-blob equivalent for text)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _safe_lf_sha256(path: Path) -> str:
    try:
        return lf_sha256(path) if path.is_file() else ""
    except OSError:
        return ""


def submodule_initialized(submodule_dir: Path) -> bool:
    """True when the vendor tree is usable at runtime.

    Real git submodule checkouts have a ``.git`` pointer. Container/packaged images
    intentionally strip nested ``.git`` after cloning the pin, so a populated
    package tree (``storyatom/__init__.py`` or SpatialLang markers) also counts
    as initialized for runtime probes.
    """
    directory = Path(submodule_dir)
    try:
        if not directory.is_dir():
            return False
        if (directory / ".git").exists():
            return any(directory.iterdir())
        # Vendored package tree without git metadata (image build).
        if (directory / "storyatom" / "__init__.py").is_file():
            return True
        if (directory / "package.json").is_file() or (directory / "pyproject.toml").is_file():
            return True
        return False
    except OSError:
        return False


def read_submodule_head(submodule_dir: Path) -> str:
    """Resolve HEAD of a checked-out submodule without invoking git.

    Follows the ``.git`` gitdir pointer file, then HEAD -> loose ref or
    packed-refs. Returns ``""`` whenever the commit cannot be resolved.
    """
    pointer = Path(submodule_dir) / ".git"
    try:
        if pointer.is_file():
            text = pointer.read_text(encoding="utf-8", errors="replace").strip()
            if not text.startswith("gitdir:"):
                return ""
            gitdir = Path(text.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (Path(submodule_dir) / gitdir).resolve()
        elif pointer.is_dir():
            gitdir = pointer
        else:
            return ""
        head = (gitdir / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    if not head.startswith("ref:"):
        return head if _COMMIT_RE.fullmatch(head) else ""
    ref = head.split(":", 1)[1].strip()
    try:
        loose = gitdir.joinpath(*ref.split("/"))
        if loose.is_file():
            value = loose.read_text(encoding="utf-8", errors="replace").strip()
            return value if _COMMIT_RE.fullmatch(value) else ""
        packed = gitdir / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith(("#", "^")):
                    continue
                parts = line.split(" ", 1)
                if len(parts) == 2 and parts[1].strip() == ref:
                    return parts[0]
    except OSError:
        return ""
    return ""


def story_atom_installed_ref(app_dir: Path | None = None) -> str:
    """The Story Atom commit actually present, or ``""`` when unknowable.

    The image build stamps the ref it installed because it strips ``.git``; a
    local checkout is a real submodule instead. Try the stamp first — in a
    container it is the only answer that exists.
    """
    base = Path(app_dir).resolve() if app_dir is not None else default_app_dir()
    submodule = vendors_root(base) / STORY_SUBMODULE
    try:
        stamp = submodule / STORY_ATOM_REF_STAMP
        if stamp.is_file():
            value = stamp.read_text(encoding="utf-8", errors="replace").strip()
            if _COMMIT_RE.fullmatch(value):
                return value
    except OSError:
        pass
    return read_submodule_head(submodule)


def _prompt_library_present(submodule: Path, package_present: bool) -> bool:
    """True only when packagePresent and the locked P2 prompt-module files exist.

    An empty ``agent_prompts/``, a dlgx-only tree, a missing pack file, or a
    pre-module roles-only tree must not count as present.
    """
    if not package_present:
        return False
    required = (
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
    )
    return all((submodule / rel).is_file() for rel in required)


def story_vendor_status(app_dir: Path | None = None) -> dict[str, Any]:
    base = Path(app_dir).resolve() if app_dir is not None else default_app_dir()
    submodule = vendors_root(base) / STORY_SUBMODULE
    package_present = (submodule / "storyatom" / "__init__.py").is_file()
    initialized = submodule_initialized(submodule)
    installed = story_atom_installed_ref(base)
    return {
        "path": submodule.as_posix(),
        "initialized": initialized,
        "head": installed,
        "installedRef": installed,
        "pinnedRef": STORY_ATOM_PINNED_REF,
        # None when the ref cannot be read at all, which is not the same claim
        # as "it matches" — an unknown vendor must never look aligned.
        "pinMatches": (installed == STORY_ATOM_PINNED_REF) if installed else None,
        "packagePresent": package_present,
        "promptLibraryPresent": _prompt_library_present(submodule, package_present),
    }


def vendor_status(app_dir: Path | None = None) -> dict[str, Any]:
    base = Path(app_dir).resolve() if app_dir is not None else default_app_dir()
    return {
        "vendorsRoot": vendors_root(base).as_posix(),
        "storyAtom": story_vendor_status(base),
    }


def vendor_lineage_summary(app_dir: Path | None = None) -> tuple[bool, str]:
    """(passed, detail) for per-run evidence checks. Never raises.

    Uninitialized submodules pass (fresh clones and cloud deploys run from the
    inline boundary alone); an initialized submodule that disagrees with the
    recorded pin or the inline artifacts fails so drift cannot go unnoticed.
    """
    try:
        status = vendor_status(app_dir)
    except Exception as exc:  # noqa: bare-except-ok - folded into a failed check detail
        return False, f"vendor status unavailable: {type(exc).__name__}"
    story = status["storyAtom"]
    passed = True
    parts: list[str] = []

    if story["packagePresent"]:
        installed = story.get("installedRef") or ""
        if story["pinMatches"] is False:
            # A vendor older than the pin does not know the phases this wire
            # sends it. Silence here is what let that ship for four days.
            passed = False
            parts.append(
                "story_atom drift: installed=%s expected=%s"
                " (check vendors/STORY_ATOM_REF and any STORY_ATOM_REF deploy override)"
                % (installed[:12] or "?", STORY_ATOM_PINNED_REF[:12])
            )
        elif story["pinMatches"]:
            parts.append(f"story_atom pin {installed[:12]} aligned")
        else:
            parts.append("story_atom package present (pin unreadable)")
    elif not story["initialized"]:
        parts.append("story_atom not initialized")
    else:
        passed = False
        parts.append("story_atom initialized but storyatom package missing")
    return passed, "; ".join(parts)


__all__ = [
    "STORY_ATOM_PINNED_REF",
    "STORY_ATOM_PIN_FILE",
    "STORY_ATOM_REF_STAMP",
    "STORY_SUBMODULE",
    "default_app_dir",
    "story_atom_installed_ref",
    "lf_sha256",
    "read_submodule_head",
    "story_vendor_status",
    "submodule_initialized",
    "vendor_lineage_summary",
    "vendor_status",
    "vendors_root",
]
