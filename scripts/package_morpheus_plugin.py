"""Validate and package the repository-owned private ChatGPT plugin."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile
import httpx
import jsonschema
from referencing import Registry, Resource
from PIL import Image
import yaml

def package(root: Path, output: Path):
    plugin = root / "plugins" / "morpheus-wire"
    if output.exists() or not output.resolve().is_relative_to(root / ".artifacts"):
        raise ValueError("Choose a new artifact path in this checkout")
    manifest = json.loads((plugin / "plugin.json").read_text(encoding="utf-8"))
    mcp = json.loads((plugin / "mcp.json").read_text(encoding="utf-8"))
    schema_receipts = {}
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as http:
        def retrieve(uri):
            parsed = httpx.URL(uri)
            if parsed.scheme != "https" or parsed.host != "agent-plugins.org" or not parsed.path.startswith("/schemas/1.0.0/"):
                raise ValueError("Unexpected schema reference")
            result = http.get(uri)
            result.raise_for_status()
            if len(result.content) > 1024 * 1024:
                raise ValueError("Schema too large")
            schema_receipts[uri] = hashlib.sha256(result.content).hexdigest()
            return Resource.from_contents(result.json())
        registry = Registry(retrieve=retrieve)
        for document in (manifest, mcp):
            schema = retrieve(document["$schema"]).contents
            jsonschema.validators.validator_for(schema)(schema, registry=registry).validate(document)
    assert manifest["name"] == plugin.name == "morpheus-wire"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    interface = manifest["extensions"]["com.openai"]["interface"]
    assert 1 <= len(interface["shortDescription"]) <= 30
    assert mcp["mcpServers"]["morpheus-wire"] == {
        "type": "streamable-http",
        "url": "https://morpheus-chatgpt-mcp-production.up.railway.app/mcp"}
    for key in ("logo", "composerIcon"):
        path = (plugin / interface[key]).resolve()
        assert path.is_relative_to(plugin.resolve()) and not path.is_symlink()
        assert path.stat().st_size <= 5 * 1024 * 1024
        with Image.open(path) as icon:
            assert icon.width == icon.height and 48 <= icon.width <= 4096
            icon.verify()
    skill = plugin / "skills" / "recall-project" / "SKILL.md"
    contents = skill.read_text(encoding="utf-8")
    metadata = yaml.safe_load(contents.split("---", 2)[1])
    assert metadata["name"] == skill.parent.name
    assert isinstance(metadata["description"], str) and metadata["description"]
    files = sorted(p for p in plugin.rglob("*") if p.is_file())
    expected = {"plugin.json", "mcp.json", "assets/icon.png", "skills/recall-project/SKILL.md",
                "skills/recall-project/references/morpheus-authority.md"}
    assert {p.relative_to(plugin).as_posix() for p in files} == expected
    records = []
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            assert not path.is_symlink() and path.resolve().is_relative_to(plugin.resolve())
            data = path.read_bytes()
            name = "morpheus-wire/" + path.relative_to(plugin).as_posix()
            archive.writestr(name, data)
            records.append({"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {r["path"] for r in records}
    return {"schema_version": 1, "plugin": manifest["name"], "version": manifest["version"],
            "archive": str(output), "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "schema_receipts": schema_receipts, "files": records, "private_save_pending": True}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = package(root, args.output.resolve())
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
