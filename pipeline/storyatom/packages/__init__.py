"""Story Atom package intake, readiness, and reference binding.

Morpheus does not import ``vendors/story_atom``. This package reads the
handoff artifacts Story Atom already wrote (``generation_packages*.json``)
and never reconstructs story meaning from raw graph nodes.
"""

from pipeline.storyatom.packages.hashes import package_hash, reference_binding_hash
from pipeline.storyatom.packages.authority import PackageAuthority, resolve_package_authority
from pipeline.storyatom.packages.planner import PlannedItem, plan_packages
from pipeline.storyatom.packages.reader import (
    HANDOFF_FORMAT,
    PackageAmbiguousError,
    PackageCorruptError,
    PackageCurrentRevisionError,
    PackageLegacyRevisionError,
    PackageIncompleteError,
    PackageManifest,
    PackageMissingError,
    PackageReadError,
    PackageStaleError,
    PackageUnsupportedSchemaError,
    discover_handoff_paths,
    load_manifest,
    load_project_manifest,
    packages_available,
    pricing_failure_detail,
)
from pipeline.storyatom.packages.registry import (
    FRESHNESS_CURRENT,
    FRESHNESS_LEGACY,
    FRESHNESS_UNVERIFIED,
    LANE_LEGACY_GRAPH,
    LANE_LEGACY_PACKAGE,
    LANE_STORYATOM_PACKAGE,
    LANE_VIDEO_V2_PACKAGE,
    PackageRegistry,
)
from pipeline.storyatom.packages.resolver import (
    BindingRequirement,
    ResolvedBindings,
    resolve_bindings,
)

__all__ = [
    "HANDOFF_FORMAT",
    "BindingRequirement",
    "FRESHNESS_CURRENT",
    "FRESHNESS_LEGACY",
    "FRESHNESS_UNVERIFIED",
    "LANE_LEGACY_GRAPH",
    "LANE_LEGACY_PACKAGE",
    "LANE_STORYATOM_PACKAGE",
    "LANE_VIDEO_V2_PACKAGE",
    "PackageAmbiguousError",
    "PackageAuthority",
    "PackageCorruptError",
    "PackageCurrentRevisionError",
    "PackageLegacyRevisionError",
    "PackageIncompleteError",
    "PackageManifest",
    "PackageMissingError",
    "PackageReadError",
    "PackageRegistry",
    "PackageStaleError",
    "PackageUnsupportedSchemaError",
    "PlannedItem",
    "ResolvedBindings",
    "discover_handoff_paths",
    "load_manifest",
    "load_project_manifest",
    "packages_available",
    "package_hash",
    "pricing_failure_detail",
    "plan_packages",
    "reference_binding_hash",
    "resolve_bindings",
    "resolve_package_authority",
]
