"""Vendor submodule pin verification (filesystem-only).

``vendors/`` holds git submodules that track a dedicated ``morpheus`` branch
on each upstream repository (see ``.gitmodules`` and ``docs/VENDORS.md``).
Runtime code never imports from ``vendors/``: SpatialLang executes through the
inline boundary at ``pipeline/spatial/spatiallang/`` and story-atom supplies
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

SPATIAL_SUBMODULE = "spatial_lang"
STORY_SUBMODULE = "story_atom"

# The Story Atom commit this checkout is written against (Story Atom main).
# SpatialLang records its pin in an inline VENDOR.md manifest; story_atom had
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

_INLINE_BOUNDARY = "pipeline/spatial/spatiallang"
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

# manifest key -> (path relative to the app dir, path inside the submodule)
SPATIAL_PINNED_ARTIFACTS: dict[str, tuple[str, str]] = {
    "registry": (
        f"{_INLINE_BOUNDARY}/spec/spatiallang-core.registry.json",
        "spec/spatiallang-core.registry.json",
    ),
    "build_prompt": (
        f"{_INLINE_BOUNDARY}/generated/prompts/spatiallang-build.prompt.txt",
        "generated/prompts/spatiallang-build.prompt.txt",
    ),
    "acts_prompt": (
        f"{_INLINE_BOUNDARY}/generated/prompts/spatiallang-acts.prompt.txt",
        "generated/prompts/spatiallang-acts.prompt.txt",
    ),
}

# Build artifacts copied beside the agent prompt stack; each must stay equal
# to its inline pinned source (see pipeline/spatial/spatiallang/VENDOR.md).
SPATIAL_PROMPT_COPIES: dict[str, str] = {
    "build_prompt": "agent_prompts/spatial3d/BUILD.prompt.txt",
    "acts_prompt": "agent_prompts/spatial3d/ACTS.prompt.txt",
}

_MANIFEST_FIELDS: dict[str, re.Pattern[str]] = {
    "source_commit": re.compile(r"^- Source commit: `([0-9a-fA-F]{40})`", re.MULTILINE),
    "registry": re.compile(r"^- Registry SHA-256: `([0-9a-f]{64})`", re.MULTILINE),
    "build_prompt": re.compile(r"^- BUILD prompt SHA-256: `([0-9a-f]{64})`", re.MULTILINE),
    "acts_prompt": re.compile(r"^- ACTS prompt SHA-256: `([0-9a-f]{64})`", re.MULTILINE),
}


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

    Real git submodule checkouts have a ``.git`` pointer. Docker/Railway images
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


def spatial_manifest_path(app_dir: Path | None = None) -> Path:
    base = Path(app_dir) if app_dir is not None else default_app_dir()
    return base / _INLINE_BOUNDARY / "VENDOR.md"


def parse_spatial_manifest(app_dir: Path | None = None) -> dict[str, str]:
    """Pin fields recorded in the inline boundary's VENDOR.md (empty on miss)."""
    result = {key: "" for key in _MANIFEST_FIELDS}
    try:
        text = spatial_manifest_path(app_dir).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    for key, pattern in _MANIFEST_FIELDS.items():
        match = pattern.search(text)
        if match:
            result[key] = match.group(1).lower()
    return result


def spatial_vendor_status(app_dir: Path | None = None) -> dict[str, Any]:
    base = Path(app_dir).resolve() if app_dir is not None else default_app_dir()
    submodule = vendors_root(base) / SPATIAL_SUBMODULE
    manifest = parse_spatial_manifest(base)
    initialized = submodule_initialized(submodule)
    head = read_submodule_head(submodule) if initialized else ""

    artifacts: list[dict[str, Any]] = []
    all_aligned = True
    for name, (inline_rel, vendor_rel) in SPATIAL_PINNED_ARTIFACTS.items():
        entry: dict[str, Any] = {
            "name": name,
            "inlinePath": inline_rel,
            "vendorPath": vendor_rel,
            "manifestSha256": manifest.get(name, ""),
            "inlineSha256": _safe_lf_sha256(base / inline_rel),
        }
        entry["inlineMatchesManifest"] = bool(
            entry["inlineSha256"] and entry["inlineSha256"] == entry["manifestSha256"]
        )
        if initialized:
            entry["vendorSha256"] = _safe_lf_sha256(submodule / vendor_rel)
            entry["vendorMatchesInline"] = bool(
                entry["vendorSha256"] and entry["vendorSha256"] == entry["inlineSha256"]
            )
        else:
            entry["vendorSha256"] = None
            entry["vendorMatchesInline"] = None

        copy_ok = True
        copy_rel = SPATIAL_PROMPT_COPIES.get(name)
        if copy_rel is not None:
            copy_sha = _safe_lf_sha256(base / copy_rel)
            entry["promptCopyPath"] = copy_rel
            entry["promptCopySha256"] = copy_sha
            copy_ok = bool(copy_sha and copy_sha == entry["inlineSha256"])
            entry["promptCopyMatchesInline"] = copy_ok

        vendor_ok = entry["vendorMatchesInline"] is not False
        entry["aligned"] = bool(entry["inlineMatchesManifest"] and copy_ok and vendor_ok)
        all_aligned = all_aligned and entry["aligned"]
        artifacts.append(entry)

    pin_matches: bool | None = None
    if initialized:
        pin_matches = bool(head and manifest["source_commit"] and head == manifest["source_commit"])
    return {
        "path": submodule.as_posix(),
        "initialized": initialized,
        "head": head,
        "manifestCommit": manifest["source_commit"],
        "pinMatchesManifest": pin_matches,
        "artifacts": artifacts,
        "artifactsAligned": all_aligned,
    }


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
        "spatialLang": spatial_vendor_status(base),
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
    spatial = status["spatialLang"]
    story = status["storyAtom"]
    passed = True
    parts: list[str] = []

    if not spatial["initialized"]:
        if spatial["artifactsAligned"]:
            parts.append("spatial_lang not initialized (inline boundary authoritative)")
        else:
            passed = False
            drifted = ",".join(item["name"] for item in spatial["artifacts"] if not item["aligned"])
            parts.append(
                "inline spatial artifacts drifted: %s (vs VENDOR.md pins / agent_prompts copies)"
                % (drifted or "unknown")
            )
    elif spatial["pinMatchesManifest"] and spatial["artifactsAligned"]:
        parts.append(f"spatial_lang pin {spatial['head'][:12]} aligned")
    else:
        passed = False
        drifted = ",".join(item["name"] for item in spatial["artifacts"] if not item["aligned"])
        parts.append(
            "spatial_lang drift: head=%s manifest=%s artifacts=%s"
            " (run scripts/sync_spatial_vendor.py)"
            % (
                spatial["head"][:12] or "?",
                (spatial["manifestCommit"] or "?")[:12],
                drifted or "none",
            )
        )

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
    "SPATIAL_PINNED_ARTIFACTS",
    "SPATIAL_PROMPT_COPIES",
    "SPATIAL_SUBMODULE",
    "STORY_ATOM_PINNED_REF",
    "STORY_ATOM_PIN_FILE",
    "STORY_ATOM_REF_STAMP",
    "STORY_SUBMODULE",
    "default_app_dir",
    "story_atom_installed_ref",
    "lf_sha256",
    "parse_spatial_manifest",
    "read_submodule_head",
    "spatial_manifest_path",
    "spatial_vendor_status",
    "story_vendor_status",
    "submodule_initialized",
    "vendor_lineage_summary",
    "vendor_status",
    "vendors_root",
]
