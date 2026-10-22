"""Rebuild the normalized R0 registration inventory from the frozen sources."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "docs" / "local-rebuild" / "r0" / "SOURCE_FREEZE.json"
OUTPUT = ROOT / "docs" / "local-rebuild" / "r0" / "PARITY_DIFF.json"


def git_value(path: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def names(pattern: str, text: str) -> set[str]:
    return set(re.findall(pattern, text))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--storyatom", type=Path)
    parser.add_argument("--morpheus", type=Path)
    args = parser.parse_args()
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    pinned = {item["name"]: item for item in freeze["sources"]}
    storyatom = args.storyatom or Path(pinned["storyatom-cloud-mcp"]["selectedPath"])
    morpheus = args.morpheus or Path(pinned["morpheus-cloud-mcp"]["selectedPath"])
    for name, path in (("storyatom-cloud-mcp", storyatom), ("morpheus-cloud-mcp", morpheus)):
        actual = git_value(path, "rev-parse", "HEAD")
        if actual != pinned[name]["commit"]:
            raise SystemExit(f"{name} source commit mismatch: {actual}")

    sa_core = names(r"\bname:\s*'((?:story_atom)_[a-z0-9_]+)'", (storyatom / "service/sa/tools.mjs").read_text(encoding="utf-8"))
    bridge = (storyatom / "service/sdk/bridge.mjs").read_text(encoding="utf-8")
    alias_region = bridge.split("const aliases = [", 1)[1].split("];", 1)[0]
    sa_aliases = names(r"\{\s*name\s*:\s*['\"]([^'\"]+)['\"]", alias_region)
    native = (storyatom / "service/sdk/native-media.mjs").read_text(encoding="utf-8")
    native_region = native.split("export const NATIVE_MEDIA_NAMES", 1)[1].split("]);", 1)[0]
    sa_native = names(r"['\"]([a-z][a-z0-9_]+)['\"]", native_region)

    mw_tools: set[str] = set()
    for path in (morpheus / "src/core/tools").glob("*.js"):
        mw_tools |= names(r"\bname:\s*'([a-z][a-z0-9_]+)'", path.read_text(encoding="utf-8"))
    host_style = (morpheus / "src/core/execution/host-style-import.js").read_text(encoding="utf-8")
    style_name = re.search(r"\bname:\s*'([a-z][a-z0-9_]+)'", host_style)
    if style_name:
        mw_tools.add(style_name.group(1))

    local_legacy = names(r'name="(morpheus_[a-z0-9_]+)"', (ROOT / "mcp/morpheus_mcp_server.py").read_text(encoding="utf-8"))
    cloud = sorted(mw_tools)
    aliases, native_names = sorted(sa_aliases), sorted(sa_native)
    obj = {
        "schemaVersion": 1,
        "capturedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sourceFreeze": "docs/local-rebuild/r0/SOURCE_FREEZE.json",
        "sources": {
            "storyatom-cloud-mcp": {"commit": pinned["storyatom-cloud-mcp"]["commit"], "manifestPath": "service/sa/tools.mjs", "registeredToolCount": len(sa_core), "registeredTools": sorted(sa_core)},
            "storyatom-sdk": {"commit": pinned["storyatom-cloud-mcp"]["commit"], "staticAliases": aliases, "staticAliasCount": len(aliases), "dynamicNativeMediaNames": native_names, "dynamicNativeMediaNameCount": len(native_names), "dynamicNativeMediaPrefix": "morpheus_"},
            "morpheus-cloud-mcp": {"commit": pinned["morpheus-cloud-mcp"]["commit"], "manifestPath": "src/core/tools/*.js plus imported styleImportTool from src/core/execution/host-style-import.js", "registeredToolCount": len(cloud), "registeredTools": cloud},
        },
        "local": {"legacyServerPath": "mcp/morpheus_mcp_server.py", "legacyRegisteredToolCount": len(local_legacy), "legacyRegisteredTools": sorted(local_legacy), "versionedLocalMcpRuntime": "contracts/local_mcp_runtime.py", "versionedLocalMcpToolHandlersRegistered": 0},
        "diff": {
            "storyatomFrozenToolsMissingFromVersionedLocalMcp": sorted(sa_core),
            "storyatomSdkStaticAliasesMissingFromVersionedLocalMcp": aliases,
            "morpheusFrozenToolsMissingFromVersionedLocalMcp": cloud,
            "morpheusFrozenNamesAbsentFromLegacyServer": sorted(mw_tools - local_legacy),
            "morpheusFrozenNamesAbsentFromStoryAtomSdkAdapter": sorted(mw_tools - sa_native),
            "morpheusSdkNativeNamesMissingFromVersionedLocalMcp": native_names,
            "counts": {"storyatomFrozen": len(sa_core), "morpheusFrozen": len(cloud), "legacyLocal": len(local_legacy), "versionedLocalMcp": 0, "morpheusMissingFromLegacy": len(mw_tools - local_legacy), "storyatomSdkAliases": len(aliases), "storyatomSdkNativeMediaNames": len(native_names), "morpheusCloudNamesAbsentFromStoryAtomSdkNativeCatalog": len(mw_tools - sa_native)},
            "interpretation": "Source-name normalization covers Story Atom core registrations, SDK static aliases and dynamic native-media allowlist, plus composed Morpheus registrations including imported styleImportTool. The versioned local runtime has zero MCP tool handlers; the legacy server is not semantic parity. Missing names are explicit. Inventory is not semantic-equivalence proof.",
        },
    }
    OUTPUT.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"PASS: pinned Story Atom {len(sa_core)} core/{len(aliases)} SDK aliases/{len(native_names)} native media; Morpheus {len(cloud)} tools; {len(mw_tools - sa_native)} Morpheus names absent from SDK native-media catalog")


if __name__ == "__main__":
    main()
