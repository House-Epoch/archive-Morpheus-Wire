"""Build a bounded deployment artifact from this checkout, not another checkout."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

def build_context(root: Path, output: Path) -> dict:
    root, output = root.resolve(), output.resolve()
    if not output.is_relative_to(root / ".artifacts") or output.exists():
        raise ValueError("Use a new output directory under this checkout's .artifacts")
    paths = subprocess.run(["git", "--no-optional-locks", "ls-files", "-z", "--",
        "core", "media", "persistence", "morpheus_chatgpt"], cwd=root, check=True,
        capture_output=True).stdout.decode("utf-8").split("\0")
    selected = sorted(p for p in paths if p.endswith(".py"))
    required = ["morpheus_chatgpt/" + p for p in
        ("__main__.py", "bootstrap.py", "server.py", "oauth_provider.py", "oauth_routes.py", "oauth_store.py")]
    if not set(required).issubset(selected):
        raise ValueError("Stage the reviewed MCP source before building")
    mapping = {p: p for p in selected}
    mapping.update({
        "morpheus_chatgpt/requirements.lock.txt": "requirements.lock.txt",
        "services/chatgpt_mcp/Dockerfile": "Dockerfile",
        "services/chatgpt_mcp/railway.json": "railway.json",
    })
    output.mkdir(parents=True)
    records = []
    for source, destination in sorted(mapping.items()):
        path = root / source
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError("Invalid deployment input: " + source)
        data = path.read_bytes()
        target = output / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        records.append({"source": source, "destination": destination, "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest()})
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                          capture_output=True, text=True).stdout.strip()
    receipt = {"schema_version": 1, "source_head": head, "created_at": datetime.now(timezone.utc).isoformat(),
        "content_digest": hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest(),
        "files": records}
    (output / "build_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {"output": str(output), "file_count": len(records),
            "source_head": head, "content_digest": receipt["content_digest"]}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build_context(Path(__file__).resolve().parents[1], args.output), indent=2))
