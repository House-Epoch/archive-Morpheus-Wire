"""Export a reviewed Git revision and pinned vendor as a deployment artifact.

This creates no checkout or worktree and never reads source from dirty working
files. Run from the existing repository; output must be new under .artifacts.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile


ROOT_PATHS = (
    ".dockerignore", "Dockerfile", "LICENSE", "railway.json", "requirements.txt",
    "access", "agent_prompts", "alpha_gating", "apps/morpheus-studio", "bin",
    "cli", "core", "legal", "mcp", "media", "observability", "persistence",
    "pipeline", "scripts", "supabase/migrations", "vendors", "web", "workers",
)
REQUIRED = (
    "Dockerfile", "railway.json", "requirements.txt", "bin/start-service.sh",
    "apps/morpheus-studio/package-lock.json", "web/gateway_app.py",
    "workers/supabase_pipeline_worker.py", "core/project_commands.py",
    "persistence/project_commands.py", "web/routes/project_metadata.py",
    "agent_prompts/runtime-ms-handoff/contracts/director-prompt-release.json",
    "agent_prompts/runtime-ms-handoff/amendments/video-tools-v2/release.json",
    "pipeline/directing/data/ms-full-av-primary-evidence.json",
    "legal/privacy-policy.md", "vendors/STORY_ATOM_REF",
)
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_FILE_BYTES = 128 * 1024 * 1024


def git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-optional-locks", *args], cwd=root, check=True,
        capture_output=True, timeout=120,
    ).stdout


def tree(root: Path, revision: str) -> dict[str, tuple[str, str]]:
    result = {}
    for row in git(root, "ls-tree", "-r", "-z", revision).split(b"\0"):
        if not row:
            continue
        info, name = row.split(b"\t", 1)
        mode, kind, oid = info.decode("ascii").split()
        if kind in {"blob", "commit"}:
            result[name.decode("utf-8")] = (mode, oid)
    return result


def export(root: Path, revision: str, paths: tuple[str, ...], output: Path,
           prefix: str, records: list[dict], allowed: set[str] | None = None) -> None:
    expected = tree(root, revision)
    total_bytes = sum(row["bytes"] for row in records)
    with tempfile.TemporaryFile() as archive:
        subprocess.run(
            ["git", "--no-optional-locks", "archive", "--format=tar", revision, *paths],
            cwd=root, stdout=archive, stderr=subprocess.PIPE, check=True, timeout=120,
        )
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:") as tar:
            for member in tar:
                if member.isdir():
                    continue
                if allowed is not None and member.name not in allowed:
                    continue
                relative = PurePosixPath(member.name)
                if (not member.isfile() or relative.is_absolute()
                        or any(p in {"", ".", "..", ".git"} for p in relative.parts)
                        or "\\" in member.name or ":" in member.name):
                    raise ValueError("Unsupported deployment path: " + member.name)
                if any(p == ".env" or (p.startswith(".env.") and p != ".env.example")
                       for p in relative.parts):
                    raise ValueError("Credential-file path in tracked inputs: " + member.name)
                identity = expected.get(member.name)
                if identity is None or identity[0] not in {"100644", "100755"}:
                    raise ValueError("Archive entry is not a regular committed blob")
                if not 0 <= member.size <= MAX_FILE_BYTES:
                    raise ValueError("Deployment file exceeds bounded export")
                stream = tar.extractfile(member)
                assert stream is not None
                data = stream.read(MAX_FILE_BYTES + 1)
                blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
                if len(data) != member.size or blob != identity[1]:
                    raise ValueError("Archive bytes differ from Git blob: " + member.name)
                if len(records) >= 50_000 or total_bytes + len(data) > MAX_TOTAL_BYTES:
                    raise ValueError("Deployment artifact exceeds total byte budget")
                destination = prefix + member.name
                target = output.joinpath(*PurePosixPath(destination).parts)
                if target.exists():
                    raise ValueError("Duplicate deployment entry: " + destination)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as handle:
                    handle.write(data)
                records.append({"path": destination, "source_revision": revision,
                                "git_blob": blob, "mode": identity[0],
                                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
                total_bytes += len(data)


def build_context(root: Path, output: Path, revision: str = "HEAD") -> dict:
    root, output = root.resolve(), output.resolve()
    artifact_root = root / ".artifacts"
    if not output.is_relative_to(artifact_root) or output == artifact_root or output.exists():
        raise ValueError("Use a new output directory within this checkout's .artifacts")
    source = git(root, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    if len(source) != 40 or any(c not in "0123456789abcdef" for c in source):
        raise ValueError("A complete Git commit is required")
    source_tree = tree(root, source)
    vendor_path = "vendors/story_atom"
    vendor_mode, vendor_revision = source_tree[vendor_path]
    if vendor_mode != "160000":
        raise ValueError("Story Atom must remain the pinned submodule")
    pin_bytes = git(root, "show", source + ":vendors/STORY_ATOM_REF")
    pin = pin_bytes.decode().strip()
    if pin != vendor_revision:
        raise ValueError("Story Atom pin file and committed gitlink disagree")
    vendor_root = root / vendor_path
    if git(vendor_root, "rev-parse", "--verify", vendor_revision + "^{commit}").decode().strip() != pin:
        raise ValueError("Pinned Story Atom Git object unavailable")
    missing = set(REQUIRED) - set(source_tree)
    if missing:
        raise ValueError("Required committed inputs absent: " + ", ".join(sorted(missing)))
    output.mkdir(parents=True, exist_ok=False)
    records: list[dict] = []
    export(root, source, ROOT_PATHS, output, "", records)
    export(vendor_root, vendor_revision, (), output, vendor_path + "/", records)
    # The existing restore helper uses this stamp after Git metadata is removed.
    # Copy the exact committed pin blob so it reuses the verified exported tree.
    stamp_path = vendor_path + "/.story_atom_ref"
    with (output / stamp_path).open("xb") as handle:
        handle.write(pin_bytes)
    records.append({
        "path": stamp_path, "source_path": "vendors/STORY_ATOM_REF",
        "source_revision": source, "git_blob": source_tree["vendors/STORY_ATOM_REF"][1],
        "mode": "100644", "bytes": len(pin_bytes),
        "sha256": hashlib.sha256(pin_bytes).hexdigest(),
    })
    paths = {row["path"] for row in records}
    missing = set(REQUIRED) - paths
    if missing:
        raise ValueError("Required deployment inputs absent: " + ", ".join(sorted(missing)))
    records.sort(key=lambda row: row["path"])
    receipt = {
        "schema_version": 1, "source_head": source, "story_atom_pin": pin,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": "committed_git_blobs_only", "new_checkout": False,
        "content_digest": hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest(),
        "files": records,
    }
    (output / "build_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in receipt.items() if k != "files"} | {
        "output": str(output), "file_count": len(records),
        "bytes": sum(row["bytes"] for row in records),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    print(json.dumps(build_context(Path(__file__).resolve().parents[1], args.output, args.revision), indent=2))
