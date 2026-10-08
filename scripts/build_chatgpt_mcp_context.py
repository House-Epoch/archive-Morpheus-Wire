"""Build the isolated MCP artifact from committed files in this checkout."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from build_service_context import export, git, tree


PACKAGES = ("core", "media", "persistence", "morpheus_chatgpt")


def build_context(root: Path, output: Path) -> dict:
    root, output = root.resolve(), output.resolve()
    artifact_root = root / ".artifacts"
    if not output.is_relative_to(artifact_root) or output == artifact_root or output.exists():
        raise ValueError("Use a new output directory under this checkout's .artifacts")
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    selected = sorted(p for p in tree(root, head)
                      if p.split("/", 1)[0] in PACKAGES and p.endswith(".py"))
    required = {"morpheus_chatgpt/" + p for p in (
        "__main__.py", "bootstrap.py", "server.py", "oauth_provider.py",
        "oauth_routes.py", "oauth_store.py", "descriptors.py", "output_models.py",
    )} | {"core/project_commands.py", "persistence/project_commands.py"}
    if not required.issubset(selected):
        raise ValueError("Commit the reviewed MCP and shared command source before building")
    mapping = {p: p for p in selected}
    mapping.update({
        "morpheus_chatgpt/requirements.lock.txt": "requirements.lock.txt",
        "services/chatgpt_mcp/Dockerfile": "Dockerfile",
        "services/chatgpt_mcp/railway.json": "railway.json",
    })
    output.mkdir(parents=True, exist_ok=False)
    exported: list[dict] = []
    export(root, head, (*PACKAGES, "services/chatgpt_mcp/Dockerfile",
                       "services/chatgpt_mcp/railway.json"), output, "", exported,
           allowed=set(mapping))
    if {r["path"] for r in exported} != set(mapping):
        raise ValueError("The committed MCP artifact is incomplete")
    records = []
    for record in sorted(exported, key=lambda row: row["path"]):
        source = record["path"]
        destination = mapping[source]
        if source != destination:
            target = output / destination
            if target.exists():
                raise ValueError("Duplicate artifact destination")
            (output / source).rename(target)
        records.append({"source": source, "destination": destination,
                        "bytes": record["bytes"], "sha256": record["sha256"],
                        "git_blob": record["git_blob"], "mode": record["mode"]})
    receipt = {
        "schema_version": 1, "source_head": head,
        "source": "committed_git_blobs_only", "new_checkout": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "content_digest": hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest(),
        "files": records,
    }
    (output / "build_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {"output": str(output), "file_count": len(records), "source_head": head,
            "content_digest": receipt["content_digest"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build_context(Path(__file__).resolve().parents[1], args.output), indent=2))
