"""Assemble the six private npm packages used by Studio. Run from a build checkout."""
import argparse
import gzip
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path


PACKAGES = {
    "morpheus-contracts": ("src", "generated", "catalog.json"),
    "morpheus-skills": ("src", "catalog", "qualification"),
    "morpheus-runtime": ("src", "migrations", "releases", "vendor/callmesh", "scripts/local-story-policy.mjs"),
    "morpheus-media": ("src",),
    "story-atom": ("src", "service", "config", "skill", "skills",
                   "display/graph-navigator/dist", "dist/navigator"),
    "SpatialLang": ("dist",),
}
EXCLUDE = {"node_modules", "tests", "test", "__pycache__", ".git"}
SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".json", ".sql", ".css",
            ".md", ".html", ".svg", ".txt", ".wasm", ".toml", ".woff2"}


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def add_bytes(tar, relative, data, executable=False):
    member = tarfile.TarInfo("package/" + relative)
    member.size = len(data)
    member.mode = 0o755 if executable else 0o644
    tar.addfile(member, io.BytesIO(data))


def collect(root, paths):
    files = {}
    for part in paths:
        location = root / part
        if not location.exists():
            raise ValueError(f"Missing build input {part} in {root.name}")
        for file in sorted(location.rglob("*") if location.is_dir() else [location]):
            relative = file.relative_to(root)
            if set(relative.parts) & EXCLUDE or file.is_dir():
                continue
            pinned_vendor = relative.parts[:2] == ("vendor", "callmesh")
            if not pinned_vendor and ((file.suffix.lower() not in SUFFIXES and not file.name.startswith("LICENSE")) or file.name.startswith(".")):
                continue
            if file.is_symlink() or not file.resolve().is_relative_to(root):
                raise ValueError(f"External package input {relative}")
            files[relative.as_posix()] = file.read_bytes()
    return files


def assemble(repo, paths, root, manifest, versions, destination):
    files = collect(root, paths)
    pkg = dict(manifest)
    for field in ("workspaces", "devDependencies", "scripts", "files"):
        pkg.pop(field, None)
    for name, spec in pkg.get("dependencies", {}).items():
        if spec.startswith(("file:", "workspace:", "link:")):
            pkg["dependencies"][name] = versions[name]
    def check_exports(item):
        if isinstance(item, dict):
            for child in item.values():
                check_exports(child)
        elif isinstance(item, str) and item.startswith("./") and "*" not in item:
            name = item[2:]
            if name != "package.json" and name not in files:
                raise ValueError(f"{repo} public export missing from archive: {name}")
    check_exports(pkg.get("exports", {}))
    if repo == "story-atom" and "display/graph-navigator/dist/graph-navigator.css" not in files:
        raise ValueError("Build the Graph Navigator stylesheet before assembling the release")
    bins = set(str(x).removeprefix("./") for x in pkg.get("bin", {}).values())
    if not bins.issubset(files):
        raise ValueError(f"{repo} missing executable: {sorted(bins - files.keys())}")
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            add_bytes(tar, "package.json", json_bytes(pkg))
            for name, data in sorted(files.items()):
                add_bytes(tar, name, data, name in bins)
    archive = buf.getvalue()
    digest = hashlib.sha256(archive).hexdigest()
    name = re.sub(r"[^\w.-]+", "-", pkg["name"]).strip("-")
    filename = f"{name}-{pkg['version']}-{digest[:16]}.tgz"
    target = destination / filename
    if target.exists() and target.read_bytes() != archive:
        raise ValueError(f"Existing artifact digest mismatch: {filename}")
    if not target.exists():
        target.write_bytes(archive)
    return dict(name=pkg["name"], version=pkg["version"], file=filename, sha256=digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repos", type=Path, required=True)
    parser.add_argument("--spatial", type=Path, required=True)
    parser.add_argument("--studio", type=Path, required=True)
    args = parser.parse_args()
    roots = {r: (args.spatial if r == "SpatialLang" else args.repos / r).resolve() for r in PACKAGES}
    manifests = {r: json.loads((p / "package.json").read_bytes()) for r, p in roots.items()}
    versions = {p["name"]: p["version"] for p in manifests.values()}
    destination = args.studio / "vendor" / "morpheus"
    destination.mkdir(parents=True, exist_ok=True)
    release = [assemble(r, paths, roots[r], manifests[r], versions, destination)
               for r, paths in PACKAGES.items()]
    studio_pkg = args.studio / "package.json"
    studio = json.loads(studio_pkg.read_bytes())
    for item in release:
        studio["dependencies"][item["name"]] = "file:vendor/morpheus/" + item["file"]
    (destination / "release.json").write_bytes(json_bytes(release))
    studio_pkg.write_bytes(json_bytes(studio))
    print(f"Assembled {len(release)} packages. Run npm install in Studio to update its lock.")


if __name__ == "__main__":
    main()
