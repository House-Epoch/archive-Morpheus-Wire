"""Restore the archive's unpublished Git commits into a new bare repository."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


def git(repo, *args, data=None):
    return subprocess.check_output(["git", "-C", str(repo), *args], input=data)


def restore_refs(repo, archive, prefix):
    manifest = json.load(archive.extractfile(prefix + "/manifest.json"))
    for oid, record in manifest["objects"].items():
        data = bytearray(archive.extractfile(prefix + "/objects/" + oid).read())
        if record["reference"]:
            existing, start, length = record["reference"]
            original = git(repo, "cat-file", "blob", existing)[start:start + length]
            for offset in reversed(record["insert_offsets"]):
                data[offset:offset] = original
        actual = git(repo, "hash-object", "-w", "-t", record["type"], "--stdin", data=data)
        if actual.decode().strip() != oid:
            raise ValueError("Reconstructed Git object failed verification: " + oid)
    for oid in manifest["commits"]:
        git(repo, "update-ref", "refs/recovery/reconstructed/" + oid, oid)


def restore(source, supplements, destination):
    destination.mkdir(parents=True, exist_ok=False)
    git(destination, "init", "--bare", "--initial-branch=archive-Morpheus-Wire")
    git(destination, "fetch", "--quiet", "--no-tags", str(source.resolve()),
        "refs/heads/archive-Morpheus-Wire:refs/heads/archive-Morpheus-Wire")
    layers = [
        ("unpublished-base", "local-product-preservation.bundle", None),
        ("unpublished-history", "historical-file-recovery.bundle", "ReferenceRecovery"),
        ("unpublished-addendum", "owner-final-history.bundle", "FinalReferences"),
    ]
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        bundle = Path(temporary) / "source.bundle"
        for layer, name, references in layers:
            with tarfile.open(supplements / (layer + ".tar.gz"), "r:gz") as archive:
                with bundle.open("wb") as out:
                    shutil.copyfileobj(archive.extractfile(name), out)
                git(destination, "bundle", "verify", str(bundle))
                git(destination, "fetch", "--quiet", "--no-tags", str(bundle),
                    "+refs/*:refs/recovery/" + layer + "/*")
                if references:
                    restore_refs(destination, archive, references)
                if layer == "unpublished-addendum":
                    expected = json.load(archive.extractfile("verified-commits.json"))
    commits = set(git(destination, "rev-list", "--all").decode().splitlines())
    missing = set(expected["original_commit_ids"]) - commits
    if missing:
        raise ValueError(f"Missing {len(missing)} unpublished commits")
    git(destination, "fsck", "--full", "--no-reflogs")
    print(f"Restored and verified {len(expected['original_commit_ids'])} unpublished commits.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_clone", type=Path)
    parser.add_argument("directory_with_decrypted_tar_files", type=Path)
    parser.add_argument("new_bare_repository", type=Path)
    args = parser.parse_args()
    restore(args.archive_clone, args.directory_with_decrypted_tar_files, args.new_bare_repository)
