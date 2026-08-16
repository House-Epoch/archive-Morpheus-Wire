"""Story Atom package intake, readiness, and reference binding.

Morpheus does not import ``vendors/story_atom``. This package reads the
handoff artifacts Story Atom already wrote (``generation_packages*.json``)
and never reconstructs story meaning from raw graph nodes.
"""

from pipeline.storyatom.packages.hashes import package_hash, reference_binding_hash
from pipeline.storyatom.packages.planner import PlannedItem, plan_packages
from pipeline.storyatom.packages.reader import (
    HANDOFF_FORMAT,
    PackageManifest,
    PackageReadError,
    discover_handoff_paths,
    load_manifest,
    load_project_manifest,
    packages_available,
)
from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.packages.resolver import (
    BindingRequirement,
    ResolvedBindings,
    resolve_bindings,
)

__all__ = [
    "HANDOFF_FORMAT",
    "BindingRequirement",
    "PackageManifest",
    "PackageReadError",
    "PackageRegistry",
    "PlannedItem",
    "ResolvedBindings",
    "discover_handoff_paths",
    "load_manifest",
    "load_project_manifest",
    "packages_available",
    "package_hash",
    "plan_packages",
    "reference_binding_hash",
    "resolve_bindings",
]
