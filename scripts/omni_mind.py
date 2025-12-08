#!/usr/bin/env python3
"""Omni-Mind - Central tracking system for tags, resources, and their relationships.

This module provides a single source of truth for tracking:
- All tag mentions across the project
- All resources (images, files) associated with tags
- Dependencies and relationships between tags and resources
- Timestamps for all changes

The log is stored as a single JSON file that gets overwritten on each update.
Other modules call into this system to register events during their processes.

Usage:
    from omni_mind import OmniMind, get_omni_mind
    
    # Get the singleton instance for a project
    mind = get_omni_mind("MyProject")
    
    # Register a tag mention
    mind.register_tag_mention("MARCUS", source="shot_1_1.txt", context="prompt")
    
    # Register a resource creation
    mind.register_resource("shot_1_1_marcus.png", tags=["MARCUS", "LOC_OFFICE"])
    
    # Find related resources
    related = mind.find_related("MARCUS")
    
    # Save (auto-saves on each change, but can force)
    mind.save()
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Any, Union

from project_config import ProjectConfig, find_workspace_root


# ============================================================================
#  DATA STRUCTURES
# ============================================================================

@dataclass
class TagEntry:
    """A tracked tag with all its mentions and associations."""
    name: str
    tag_type: str = "unknown"  # character, location, prop, brand, style
    first_seen: str = ""
    last_updated: str = ""
    mention_count: int = 0
    mentions: List[Dict[str, Any]] = field(default_factory=list)  # [{source, context, timestamp}]
    resources: List[str] = field(default_factory=list)  # resource IDs
    related_tags: List[str] = field(default_factory=list)  # co-occurring tags
    reference_path: Optional[str] = None  # path to reference image/file


@dataclass
class ResourceEntry:
    """A tracked resource (image, file) with its tag associations."""
    resource_id: str  # unique identifier (usually filename or path)
    resource_type: str = "unknown"  # image, document, config, etc.
    path: str = ""
    created: str = ""
    last_updated: str = ""
    tags: List[str] = field(default_factory=list)
    source_operation: str = ""  # what created this (e.g., "storyboard_generation")
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OmniMindLog:
    """The complete omni-mind log structure."""
    project_name: str
    last_updated: str = ""
    total_tags: int = 0
    total_resources: int = 0
    total_relationships: int = 0
    tags: Dict[str, Dict] = field(default_factory=dict)
    resources: Dict[str, Dict] = field(default_factory=dict)
    tag_relationships: Dict[str, List[str]] = field(default_factory=dict)  # tag -> [related_tags]
    resource_dependencies: Dict[str, List[str]] = field(default_factory=dict)  # resource -> [dependent_resources]


# ============================================================================
#  OMNI-MIND CORE CLASS
# ============================================================================

class OmniMind:
    """Central tracking system for tags, resources, and relationships."""
    
    LOG_FILENAME = "omni_mind.json"
    
    def __init__(self, project_name: str, workspace_root: Optional[Path] = None):
        """Initialize OmniMind for a project.
        
        Args:
            project_name: Name of the project
            workspace_root: Optional workspace root (auto-detected if not provided)
        """
        self.workspace_root = workspace_root or find_workspace_root()
        self.project_name = project_name
        
        # Log file location - in project's config directory
        self.project_dir = self.workspace_root / "projects" / project_name
        self.config_dir = self.project_dir / "config"
        self.log_path = self.config_dir / self.LOG_FILENAME
        
        # Thread safety
        self._lock = threading.Lock()
        
        # Load or initialize log
        self.log = self._load_or_init()
    
    def _now(self) -> str:
        """Get current timestamp as ISO string."""
        return datetime.now().isoformat()
    
    def _load_or_init(self) -> OmniMindLog:
        """Load existing log or create new one."""
        if self.log_path.exists():
            try:
                with self.log_path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                return OmniMindLog(
                    project_name=data.get("project_name", self.project_name),
                    last_updated=data.get("last_updated", ""),
                    total_tags=data.get("total_tags", 0),
                    total_resources=data.get("total_resources", 0),
                    total_relationships=data.get("total_relationships", 0),
                    tags=data.get("tags", {}),
                    resources=data.get("resources", {}),
                    tag_relationships=data.get("tag_relationships", {}),
                    resource_dependencies=data.get("resource_dependencies", {})
                )
            except (json.JSONDecodeError, KeyError) as e:
                print(f"[OMNI-MIND] Warning: Could not load log, starting fresh: {e}")
        
        return OmniMindLog(project_name=self.project_name, last_updated=self._now())
    
    def save(self) -> None:
        """Save the current log to disk (overwrites existing)."""
        with self._lock:
            self.config_dir.mkdir(parents=True, exist_ok=True)
            
            # Update counts
            self.log.last_updated = self._now()
            self.log.total_tags = len(self.log.tags)
            self.log.total_resources = len(self.log.resources)
            self.log.total_relationships = sum(len(v) for v in self.log.tag_relationships.values())
            
            # Convert to dict and save
            log_dict = asdict(self.log)
            with self.log_path.open("w", encoding="utf-8") as f:
                json.dump(log_dict, f, indent=2, ensure_ascii=False)
    
    def _auto_save(self) -> None:
        """Auto-save after each modification."""
        self.save()

    # ─────────────────────────────────────────────────────────────────────
    #  TAG TRACKING
    # ─────────────────────────────────────────────────────────────────────

    def register_tag_mention(
        self,
        tag_name: str,
        source: str,
        context: str = "unknown",
        tag_type: str = None,
        reference_path: str = None
    ) -> None:
        """Register a tag mention from any source.

        Args:
            tag_name: The tag name (e.g., "MARCUS", "LOC_OFFICE")
            source: Where this mention came from (file path, function name, etc.)
            context: Type of context (prompt, script, config, generation, etc.)
            tag_type: Optional type override (character, location, prop, brand, style)
            reference_path: Optional path to reference image/file
        """
        with self._lock:
            tag_name = tag_name.upper().strip("[]")
            now = self._now()

            if tag_name not in self.log.tags:
                # Infer tag type from name if not provided
                if not tag_type:
                    tag_type = self._infer_tag_type(tag_name)

                self.log.tags[tag_name] = {
                    "name": tag_name,
                    "tag_type": tag_type,
                    "first_seen": now,
                    "last_updated": now,
                    "mention_count": 0,
                    "mentions": [],
                    "resources": [],
                    "related_tags": [],
                    "reference_path": reference_path
                }

            tag_entry = self.log.tags[tag_name]
            tag_entry["last_updated"] = now
            tag_entry["mention_count"] += 1
            tag_entry["mentions"].append({
                "source": source,
                "context": context,
                "timestamp": now
            })

            if reference_path and not tag_entry.get("reference_path"):
                tag_entry["reference_path"] = reference_path

        self._auto_save()

    def _infer_tag_type(self, tag_name: str) -> str:
        """Infer tag type from its name prefix."""
        prefixes = {
            "LOC_": "location",
            "ENV_": "environment",
            "PROP_": "prop",
            "BRAND_": "brand",
            "STYLE_": "style",
            "CHAR_": "character"
        }
        for prefix, tag_type in prefixes.items():
            if tag_name.startswith(prefix):
                return tag_type
        return "character"  # Default to character

    def register_tags_batch(
        self,
        tags: List[str],
        source: str,
        context: str = "unknown"
    ) -> None:
        """Register multiple tag mentions at once and update relationships."""
        # Register each tag
        for tag in tags:
            self.register_tag_mention(tag, source, context)

        # Update co-occurrence relationships
        if len(tags) > 1:
            self._update_tag_relationships(tags)

    def _update_tag_relationships(self, tags: List[str]) -> None:
        """Update tag relationships based on co-occurrence."""
        with self._lock:
            tags = [t.upper().strip("[]") for t in tags]

            for tag in tags:
                if tag not in self.log.tag_relationships:
                    self.log.tag_relationships[tag] = []

                for other_tag in tags:
                    if other_tag != tag and other_tag not in self.log.tag_relationships[tag]:
                        self.log.tag_relationships[tag].append(other_tag)

                # Also update the tag entry's related_tags
                if tag in self.log.tags:
                    for other_tag in tags:
                        if other_tag != tag and other_tag not in self.log.tags[tag]["related_tags"]:
                            self.log.tags[tag]["related_tags"].append(other_tag)

        self._auto_save()

    # ─────────────────────────────────────────────────────────────────────
    #  RESOURCE TRACKING
    # ─────────────────────────────────────────────────────────────────────

    def register_resource(
        self,
        resource_id: str,
        tags: List[str] = None,
        resource_type: str = "unknown",
        path: str = None,
        source_operation: str = "",
        metadata: Dict[str, Any] = None
    ) -> None:
        """Register a resource (image, file) with its tag associations.

        Args:
            resource_id: Unique identifier (usually filename)
            tags: List of tags associated with this resource
            resource_type: Type of resource (image, document, config, etc.)
            path: Full path to the resource
            source_operation: What operation created this resource
            metadata: Additional metadata (dimensions, format, etc.)
        """
        with self._lock:
            now = self._now()
            tags = [t.upper().strip("[]") for t in (tags or [])]

            if resource_id not in self.log.resources:
                self.log.resources[resource_id] = {
                    "resource_id": resource_id,
                    "resource_type": resource_type,
                    "path": path or "",
                    "created": now,
                    "last_updated": now,
                    "tags": tags,
                    "source_operation": source_operation,
                    "metadata": metadata or {}
                }
            else:
                # Update existing
                res = self.log.resources[resource_id]
                res["last_updated"] = now
                res["path"] = path or res["path"]
                res["source_operation"] = source_operation or res["source_operation"]
                if metadata:
                    res["metadata"].update(metadata)
                # Merge tags
                for tag in tags:
                    if tag not in res["tags"]:
                        res["tags"].append(tag)

            # Link resource to tags
            for tag in tags:
                if tag in self.log.tags:
                    if resource_id not in self.log.tags[tag]["resources"]:
                        self.log.tags[tag]["resources"].append(resource_id)

        # Update tag relationships based on resource tags
        if tags and len(tags) > 1:
            self._update_tag_relationships(tags)

        self._auto_save()

    def register_resource_dependency(
        self,
        resource_id: str,
        depends_on: List[str]
    ) -> None:
        """Register that a resource depends on other resources.

        Args:
            resource_id: The dependent resource
            depends_on: List of resource IDs this resource depends on
        """
        with self._lock:
            if resource_id not in self.log.resource_dependencies:
                self.log.resource_dependencies[resource_id] = []

            for dep in depends_on:
                if dep not in self.log.resource_dependencies[resource_id]:
                    self.log.resource_dependencies[resource_id].append(dep)

        self._auto_save()

    # ─────────────────────────────────────────────────────────────────────
    #  QUERY METHODS
    # ─────────────────────────────────────────────────────────────────────

    def find_related(self, tag_name: str) -> Dict[str, Any]:
        """Find all resources and tags related to a given tag.

        Args:
            tag_name: The tag to search for

        Returns:
            Dict with 'resources', 'related_tags', 'mentions'
        """
        tag_name = tag_name.upper().strip("[]")

        if tag_name not in self.log.tags:
            return {"resources": [], "related_tags": [], "mentions": []}

        tag_entry = self.log.tags[tag_name]
        return {
            "resources": tag_entry.get("resources", []),
            "related_tags": tag_entry.get("related_tags", []),
            "mentions": tag_entry.get("mentions", []),
            "reference_path": tag_entry.get("reference_path")
        }

    def find_resources_by_tag(self, tag_name: str) -> List[Dict]:
        """Find all resources associated with a tag.

        Args:
            tag_name: The tag to search for

        Returns:
            List of resource entries
        """
        tag_name = tag_name.upper().strip("[]")

        if tag_name not in self.log.tags:
            return []

        resource_ids = self.log.tags[tag_name].get("resources", [])
        return [self.log.resources[rid] for rid in resource_ids if rid in self.log.resources]

    def find_tags_by_resource(self, resource_id: str) -> List[str]:
        """Find all tags associated with a resource.

        Args:
            resource_id: The resource to search for

        Returns:
            List of tag names
        """
        if resource_id not in self.log.resources:
            return []

        return self.log.resources[resource_id].get("tags", [])

    def get_tag_info(self, tag_name: str) -> Optional[Dict]:
        """Get full information about a tag."""
        tag_name = tag_name.upper().strip("[]")
        return self.log.tags.get(tag_name)

    def get_resource_info(self, resource_id: str) -> Optional[Dict]:
        """Get full information about a resource."""
        return self.log.resources.get(resource_id)

    def get_all_tags(self) -> List[str]:
        """Get list of all tracked tags."""
        return list(self.log.tags.keys())

    def get_all_resources(self) -> List[str]:
        """Get list of all tracked resource IDs."""
        return list(self.log.resources.keys())

    def get_tags_by_type(self, tag_type: str) -> List[str]:
        """Get all tags of a specific type."""
        return [
            name for name, entry in self.log.tags.items()
            if entry.get("tag_type") == tag_type
        ]

    def get_affected_resources(self, tag_name: str) -> List[str]:
        """Get all resources that would be affected if a tag changes.

        This includes direct resources and resources that depend on them.
        """
        tag_name = tag_name.upper().strip("[]")
        affected = set()

        # Direct resources
        if tag_name in self.log.tags:
            direct = self.log.tags[tag_name].get("resources", [])
            affected.update(direct)

            # Find resources that depend on these
            for res_id, deps in self.log.resource_dependencies.items():
                if any(d in affected for d in deps):
                    affected.add(res_id)

        return list(affected)

    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of the omni-mind state."""
        return {
            "project_name": self.log.project_name,
            "last_updated": self.log.last_updated,
            "total_tags": len(self.log.tags),
            "total_resources": len(self.log.resources),
            "total_relationships": sum(len(v) for v in self.log.tag_relationships.values()),
            "tags_by_type": {
                "character": len(self.get_tags_by_type("character")),
                "location": len(self.get_tags_by_type("location")),
                "environment": len(self.get_tags_by_type("environment")),
                "prop": len(self.get_tags_by_type("prop")),
                "brand": len(self.get_tags_by_type("brand")),
                "style": len(self.get_tags_by_type("style"))
            }
        }

    def print_summary(self) -> None:
        """Print a formatted summary of the omni-mind state."""
        summary = self.get_summary()
        print("\n" + "=" * 60)
        print(f"  OMNI-MIND: {summary['project_name']}")
        print("=" * 60)
        print(f"  Last Updated: {summary['last_updated']}")
        print(f"  Total Tags: {summary['total_tags']}")
        print(f"  Total Resources: {summary['total_resources']}")
        print(f"  Total Relationships: {summary['total_relationships']}")
        print("-" * 60)
        print("  Tags by Type:")
        for tag_type, count in summary['tags_by_type'].items():
            if count > 0:
                print(f"    {tag_type}: {count}")
        print("=" * 60 + "\n")


# ============================================================================
#  SINGLETON PATTERN & CONVENIENCE FUNCTIONS
# ============================================================================

_instances: Dict[str, OmniMind] = {}
_global_lock = threading.Lock()


def get_omni_mind(project_name: str, workspace_root: Optional[Path] = None) -> OmniMind:
    """Get or create the OmniMind instance for a project.

    This ensures only one instance exists per project (singleton pattern).

    Args:
        project_name: Name of the project
        workspace_root: Optional workspace root

    Returns:
        OmniMind instance for the project
    """
    with _global_lock:
        if project_name not in _instances:
            _instances[project_name] = OmniMind(project_name, workspace_root)
        return _instances[project_name]


def register_tag(project_name: str, tag_name: str, source: str, context: str = "unknown") -> None:
    """Convenience function to register a tag mention."""
    get_omni_mind(project_name).register_tag_mention(tag_name, source, context)


def register_tags(project_name: str, tags: List[str], source: str, context: str = "unknown") -> None:
    """Convenience function to register multiple tag mentions."""
    get_omni_mind(project_name).register_tags_batch(tags, source, context)


def register_resource(
    project_name: str,
    resource_id: str,
    tags: List[str] = None,
    resource_type: str = "unknown",
    path: str = None,
    source_operation: str = ""
) -> None:
    """Convenience function to register a resource."""
    get_omni_mind(project_name).register_resource(
        resource_id, tags, resource_type, path, source_operation
    )


def find_related(project_name: str, tag_name: str) -> Dict[str, Any]:
    """Convenience function to find related resources and tags."""
    return get_omni_mind(project_name).find_related(tag_name)


# ============================================================================
#  PROJECT SCANNER
# ============================================================================

def scan_project(project_name: str, verbose: bool = True) -> OmniMind:
    """Scan an existing project and populate omni-mind with tags and resources.

    This scans:
    - WORLD_BIBLE.json for characters, locations, props
    - character_config.json for character references
    - Storyboard_Prompts.txt for tag mentions
    - Output images for generated resources

    Args:
        project_name: Name of the project to scan
        verbose: Print progress messages

    Returns:
        The populated OmniMind instance
    """
    import re
    import json

    mind = get_omni_mind(project_name)
    config = ProjectConfig(project_name)

    tag_pattern = re.compile(r'\[([A-Z][A-Z0-9_]*)\]')

    if verbose:
        print(f"\n[OMNI-MIND] Scanning project: {project_name}")

    # 1. Scan WORLD_BIBLE.json
    world_bible_path = config.script_dir / "WORLD_BIBLE.json"
    if world_bible_path.exists():
        if verbose:
            print(f"  Scanning WORLD_BIBLE.json...")
        try:
            with world_bible_path.open("r", encoding="utf-8") as f:
                world_bible = json.load(f)

            # Extract characters
            for char in world_bible.get("characters", []):
                if isinstance(char, dict):
                    char_id = char.get("id", "")
                    if char_id:
                        mind.register_tag_mention(
                            char_id,
                            source="WORLD_BIBLE.json",
                            context="world_bible",
                            tag_type="character"
                        )

            # Extract locations
            for loc in world_bible.get("locations", []):
                if isinstance(loc, dict):
                    loc_id = loc.get("id", "")
                    if loc_id:
                        mind.register_tag_mention(
                            loc_id,
                            source="WORLD_BIBLE.json",
                            context="world_bible",
                            tag_type="location"
                        )
        except Exception as e:
            if verbose:
                print(f"    Warning: Could not parse WORLD_BIBLE.json: {e}")

    # 2. Scan character_config.json
    if config.character_config_path.exists():
        if verbose:
            print(f"  Scanning character_config.json...")
        try:
            char_config = config.load_character_config()

            for char_id, char_data in char_config.get("characters", {}).items():
                # Determine tag type
                if char_id.startswith("loc_") or char_id.startswith("env_"):
                    tag_type = "location"
                elif char_id.startswith("prop_"):
                    tag_type = "prop"
                elif char_id.startswith("brand_"):
                    tag_type = "brand"
                elif char_id.startswith("style_"):
                    tag_type = "style"
                else:
                    tag_type = "character"

                # Get reference path
                ref_path = (
                    char_data.get("character_reference_sheet") or
                    char_data.get("labeled_image") or
                    char_data.get("reference_image")
                )

                mind.register_tag_mention(
                    char_id.upper(),
                    source="character_config.json",
                    context="config",
                    tag_type=tag_type,
                    reference_path=ref_path
                )

                # Register reference as resource
                if ref_path:
                    mind.register_resource(
                        resource_id=Path(ref_path).name,
                        tags=[char_id.upper()],
                        resource_type="reference_image",
                        path=ref_path,
                        source_operation="character_config"
                    )
        except Exception as e:
            if verbose:
                print(f"    Warning: Could not parse character_config.json: {e}")

    # 3. Scan Storyboard_Prompts.txt
    if config.storyboard_prompts_path.exists():
        if verbose:
            print(f"  Scanning Storyboard_Prompts.txt...")
        try:
            content = config.storyboard_prompts_path.read_text(encoding="utf-8")

            # Find all tags in the file
            tags_found = tag_pattern.findall(content)
            unique_tags = list(set(tags_found))

            for tag in unique_tags:
                mind.register_tag_mention(
                    tag,
                    source="Storyboard_Prompts.txt",
                    context="storyboard_prompt"
                )

            if verbose:
                print(f"    Found {len(unique_tags)} unique tags")
        except Exception as e:
            if verbose:
                print(f"    Warning: Could not parse Storyboard_Prompts.txt: {e}")

    # 4. Scan output images
    if config.storyboard_images_dir.exists():
        if verbose:
            print(f"  Scanning storyboard_images/...")

        image_extensions = {".png", ".jpg", ".jpeg", ".webp"}
        for img_path in config.storyboard_images_dir.iterdir():
            if img_path.suffix.lower() in image_extensions:
                # Try to extract tags from filename
                filename = img_path.stem.upper()
                tags_in_name = tag_pattern.findall(filename)

                mind.register_resource(
                    resource_id=img_path.name,
                    tags=tags_in_name,
                    resource_type="storyboard_image",
                    path=str(img_path),
                    source_operation="storyboard_generation"
                )

        if verbose:
            print(f"    Registered {len(list(config.storyboard_images_dir.iterdir()))} images")

    if verbose:
        mind.print_summary()

    return mind


# ============================================================================
#  CLI INTERFACE
# ============================================================================

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python omni_mind.py <project_name> [command]")
        print("Commands: summary, tags, resources, find <tag>, scan")
        sys.exit(1)

    project = sys.argv[1]
    command = sys.argv[2] if len(sys.argv) > 2 else "summary"

    if command == "scan":
        scan_project(project, verbose=True)
    else:
        mind = get_omni_mind(project)

        if command == "summary":
            mind.print_summary()
        elif command == "tags":
            print(f"\nTags in {project}:")
            for tag in mind.get_all_tags():
                info = mind.get_tag_info(tag)
                print(f"  [{tag}] ({info['tag_type']}) - {info['mention_count']} mentions")
        elif command == "resources":
            print(f"\nResources in {project}:")
            for res_id in mind.get_all_resources():
                info = mind.get_resource_info(res_id)
                print(f"  {res_id} ({info['resource_type']}) - tags: {info['tags']}")
        elif command == "find" and len(sys.argv) > 3:
            tag = sys.argv[3]
            related = mind.find_related(tag)
            print(f"\nRelated to [{tag}]:")
            print(f"  Resources: {related['resources']}")
            print(f"  Related Tags: {related['related_tags']}")
            print(f"  Mentions: {len(related['mentions'])}")
        else:
            print(f"Unknown command: {command}")
