"""Restore a source repository from an archive clone to a NEW bare repository."""
import argparse
import json
from pathlib import Path
import subprocess


def git(repo, *args, data=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=data, stdout=subprocess.PIPE,
        check=True,
    ).stdout


def restore(archive, name, destination):
    branch = "archive-Morpheus-Wire"
    index = json.loads(git(archive, "show", f"{branch}:remote-inventory.json"))
    source = next((r for r in index if r["name"] == name), None)
    if source is None:
        raise SystemExit(f"Unknown archived repository {name!r}")
    destination.mkdir(parents=True, exist_ok=False)
    git(destination, "init", "--bare", "--initial-branch=" + source["default_branch"])
    if not source["refs"]:
        return
    git(destination, "fetch", "--quiet", "--no-tags", str(archive.resolve()), branch)
    updates = []
    entries = [entry.split() for entry in source["refs"]]
    probes = "".join(oid + "\n" for _, oid in entries).encode()
    availability = git(destination, "cat-file", "--batch-check=%(objecttype)", data=probes)
    for (ref, oid), object_type in zip(entries, availability.splitlines(), strict=True):
        if object_type.endswith(b" missing"):
            tag = git(archive, "show", f"{branch}:annotated-tag-objects/{oid}")
            actual = git(destination, "hash-object", "-t", "tag", "-w", "--stdin", data=tag)
            if actual.decode().strip() != oid:
                raise ValueError(f"Tag object failed verification: {oid}")
        updates.append(f"create {ref} {oid}\n")
    git(destination, "update-ref", "--stdin", data="".join(updates).encode())
    actual = git(destination, "for-each-ref", "--format=%(refname) %(objectname)")
    if sorted(actual.decode().splitlines()) != sorted(source["refs"]):
        raise ValueError(f"Restored refs differ for {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_name")
    parser.add_argument("new_destination", type=Path)
    parser.add_argument("--archive", type=Path, default=Path.cwd())
    args = parser.parse_args()
    restore(args.archive, args.source_name, args.new_destination)
