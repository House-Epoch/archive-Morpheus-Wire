"""Sync the pinned SpatialLang artifacts from the vendors/spatial_lang submodule.

Usage:
    python scripts/sync_spatial_vendor.py            # check only; exit 1 on drift
    python scripts/sync_spatial_vendor.py --apply    # copy artifacts + rewrite VENDOR.md pin block

Only the byte-pinned artifacts (registry plus generated BUILD/ACTS prompts),
their agent_prompts/spatial3d copies, and the generated prompts manifest are
managed here. Engine and renderer code under pipeline/spatial/spatiallang/
carries deliberate wire-side adaptations (see VENDOR.md "Local adaptations")
and is ported by hand — review `git -C vendors/spatial_lang diff <old-pin>
<new-pin>` whenever the pin advances.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.vendor_pins import (
    SPATIAL_PINNED_ARTIFACTS,
    SPATIAL_PROMPT_COPIES,
    SPATIAL_SUBMODULE,
    lf_sha256,
    read_submodule_head,
    spatial_manifest_path,
    submodule_initialized,
    vendors_root,
)

PROMPTS_MANIFEST_SOURCE = "generated/prompts/spatiallang-prompts.manifest.json"
PROMPTS_MANIFEST_TARGETS = (
    "pipeline/spatial/spatiallang/generated/prompts/spatiallang-prompts.manifest.json",
    "agent_prompts/spatial3d/manifest.json",
)

_PIN_LINES = {
    "source_commit": "- Source commit: `{value}`",
    "design": "- Design/profile version: `{value}`",
    "wire": "- Wire revision: `{value}`",
    "registry": "- Registry SHA-256: `{value}`",
    "build_prompt": "- BUILD prompt SHA-256: `{value}`",
    "acts_prompt": "- ACTS prompt SHA-256: `{value}`",
}
_PIN_PATTERNS = {
    "source_commit": re.compile(r"^- Source commit: `[0-9a-fA-F]{40}`$", re.MULTILINE),
    "design": re.compile(r"^- Design/profile version: `[^`]*`$", re.MULTILINE),
    "wire": re.compile(r"^- Wire revision: `[^`]*`$", re.MULTILINE),
    "registry": re.compile(r"^- Registry SHA-256: `[0-9a-f]{64}`$", re.MULTILINE),
    "build_prompt": re.compile(r"^- BUILD prompt SHA-256: `[0-9a-f]{64}`$", re.MULTILINE),
    "acts_prompt": re.compile(r"^- ACTS prompt SHA-256: `[0-9a-f]{64}`$", re.MULTILINE),
}


def _lf_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _render_pin_block(manifest_file: Path, values: dict[str, str]) -> str:
    """Return VENDOR.md text with the pin lines replaced; never writes."""
    text = manifest_file.read_text(encoding="utf-8")
    for key, value in values.items():
        replacement = _PIN_LINES[key].format(value=value)
        text, count = _PIN_PATTERNS[key].subn(replacement, text, count=1)
        if count != 1:
            raise SystemExit(f"VENDOR.md pin line for {key!r} not found; refusing to apply")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--apply",
        action="store_true",
        help="copy drifted artifacts from the submodule and rewrite the VENDOR.md pin block",
    )
    args = parser.parse_args(argv)

    submodule = vendors_root(APP_DIR) / SPATIAL_SUBMODULE
    if not submodule_initialized(submodule):
        print(
            json.dumps(
                {
                    "status": "unavailable",
                    "detail": f"submodule not initialized at {submodule.as_posix()}"
                    " (git submodule update --init vendors/spatial_lang)",
                },
                indent=2,
            )
        )
        return 2

    head = read_submodule_head(submodule)
    rows: list[dict[str, Any]] = []
    drift = False
    for name, (inline_rel, vendor_rel) in SPATIAL_PINNED_ARTIFACTS.items():
        vendor_path = submodule / vendor_rel
        inline_path = APP_DIR / inline_rel
        vendor_sha = lf_sha256(vendor_path) if vendor_path.is_file() else ""
        inline_sha = lf_sha256(inline_path) if inline_path.is_file() else ""
        in_sync = bool(vendor_sha) and vendor_sha == inline_sha
        rows.append(
            {
                "artifact": name,
                "vendorSha256": vendor_sha,
                "inlineSha256": inline_sha,
                "inSync": in_sync,
            }
        )
        drift = drift or not in_sync

    applied = False
    if args.apply:
        # Read and validate everything before the first write so a failure
        # cannot leave a half-applied tree.
        payloads: dict[str, bytes] = {}
        for name, (_inline_rel, vendor_rel) in SPATIAL_PINNED_ARTIFACTS.items():
            source = submodule / vendor_rel
            if not source.is_file():
                raise SystemExit(f"vendor artifact missing at {source.as_posix()}; refusing to apply")
            payloads[name] = _lf_bytes(source)
        manifest_source = submodule / PROMPTS_MANIFEST_SOURCE
        if not manifest_source.is_file():
            raise SystemExit(
                f"vendor prompts manifest missing at {manifest_source.as_posix()}; refusing to apply"
            )
        manifest_payload = _lf_bytes(manifest_source)
        try:
            registry = json.loads(payloads["registry"])
        except ValueError as exc:
            raise SystemExit(f"vendor registry is not valid JSON: {exc}") from exc
        # Payloads are already LF-normalized, so hashing them equals
        # lf_sha256() of the files written below.
        pin_values = {
            "source_commit": head or "0" * 40,
            "design": str(registry.get("version", "")),
            "wire": str(registry.get("wireRevision", "")),
            "registry": hashlib.sha256(payloads["registry"]).hexdigest(),
            "build_prompt": hashlib.sha256(payloads["build_prompt"]).hexdigest(),
            "acts_prompt": hashlib.sha256(payloads["acts_prompt"]).hexdigest(),
        }
        manifest_file = spatial_manifest_path(APP_DIR)
        rendered_manifest = _render_pin_block(manifest_file, pin_values)

        for name, (inline_rel, _vendor_rel) in SPATIAL_PINNED_ARTIFACTS.items():
            (APP_DIR / inline_rel).write_bytes(payloads[name])
            copy_rel = SPATIAL_PROMPT_COPIES.get(name)
            if copy_rel is not None:
                (APP_DIR / copy_rel).write_bytes(payloads[name])
        for target in PROMPTS_MANIFEST_TARGETS:
            (APP_DIR / target).write_bytes(manifest_payload)
        manifest_file.write_text(rendered_manifest, encoding="utf-8", newline="\n")
        applied = True

    print(
        json.dumps(
            {
                "status": "applied" if applied else ("drift" if drift else "in-sync"),
                "submoduleHead": head,
                "artifacts": rows,
            },
            indent=2,
        )
    )
    if applied:
        print(
            "Pinned artifacts synced. Port engine/renderer changes by hand, then run"
            " `python -m pipeline.testbed --doctor` and the test suite before committing"
            " the submodule pin, artifacts, and VENDOR.md together.",
            file=sys.stderr,
        )
    return 0 if (applied or not drift) else 1


if __name__ == "__main__":
    raise SystemExit(main())
