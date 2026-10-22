"""Validate R0 schema catalogs and normalized source inventory consistency."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "contracts" / "local-mcp" / "v1" / "schemas"
R0 = ROOT / "docs" / "local-rebuild" / "r0"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    schema_paths = sorted(SCHEMAS.glob("*.json"))
    if len(schema_paths) != 4:
        raise SystemExit(f"expected 4 contract schemas, found {len(schema_paths)}")
    for path in schema_paths:
        Draft202012Validator.check_schema(load(path))

    registry = load(R0 / "MODEL_REGISTRY.json")
    diff = load(R0 / "PARITY_DIFF.json")
    counts = diff["diff"]["counts"]
    sources = diff["sources"]
    expected = {
        "storyatomFrozen": len(sources["storyatom-cloud-mcp"]["registeredTools"]),
        "morpheusFrozen": len(sources["morpheus-cloud-mcp"]["registeredTools"]),
        "storyatomSdkAliases": len(sources["storyatom-sdk"]["staticAliases"]),
        "storyatomSdkNativeMediaNames": len(sources["storyatom-sdk"]["dynamicNativeMediaNames"]),
    }
    if any(counts[key] != value for key, value in expected.items()):
        raise SystemExit("normalized source registration counts do not match listed names")
    providers = registry["providers"]
    if {provider["providerId"] for provider in providers} != {"claude", "codex", "agy", "grok", "kimi"}:
        raise SystemExit("provider registry does not match the installed cli-route provider set")
    for provider in providers:
        for field in ("exactModelId", "contextLimit", "vision", "toolUse", "concurrency"):
            if field not in provider.get("fieldStatus", {}):
                raise SystemExit(f"{provider['providerId']} lacks explicit status for {field}")
    print(
        f"PASS: {len(schema_paths)} schemas; {len(providers)} providers; "
        f"Story Atom {expected['storyatomFrozen']} core/{expected['storyatomSdkAliases']} SDK aliases/"
        f"{expected['storyatomSdkNativeMediaNames']} native-media names; "
        f"Morpheus {expected['morpheusFrozen']} frozen tool names"
    )


if __name__ == "__main__":
    main()
