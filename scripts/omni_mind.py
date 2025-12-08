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
    mentions: List[Dict[str, Any]] = field(default_factory=list)  # [{source, context, timestamp, frame_id, scene, line_range}]
    resources: List[str] = field(default_factory=list)  # resource IDs
    related_tags: List[str] = field(default_factory=list)  # co-occurring tags
    related_tags_weighted: Dict[str, int] = field(default_factory=dict)  # {tag: co-occurrence_count}
    reference_path: Optional[str] = None  # path to reference image/file
    canonical_name: Optional[str] = None  # canonical form if this is an alias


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
    tag_relationships_weighted: Dict[str, Dict[str, int]] = field(default_factory=dict)  # tag -> {related_tag: count}
    resource_dependencies: Dict[str, List[str]] = field(default_factory=dict)  # resource -> [dependent_resources]
    # Inverted indexes for fast lookups
    tag_to_frames: Dict[str, List[str]] = field(default_factory=dict)  # tag -> [frame_ids]
    frame_to_tags: Dict[str, List[str]] = field(default_factory=dict)  # frame_id -> [tags]
    # Cached aggregates
    cached_aggregates: Dict[str, Any] = field(default_factory=dict)  # {top_tags, tags_by_type, etc}
    # Tag taxonomy registry
    tag_registry: Dict[str, Dict[str, Any]] = field(default_factory=dict)  # {tag: {canonical, aliases, human_name}}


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
        self.backup_dir = self.config_dir / "omni_mind_backups"
        self.journal_path = self.config_dir / "omni_mind.journal"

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
                    tag_relationships_weighted=data.get("tag_relationships_weighted", {}),
                    resource_dependencies=data.get("resource_dependencies", {}),
                    tag_to_frames=data.get("tag_to_frames", {}),
                    frame_to_tags=data.get("frame_to_tags", {}),
                    cached_aggregates=data.get("cached_aggregates", {}),
                    tag_registry=data.get("tag_registry", {})
                )
            except (json.JSONDecodeError, KeyError) as e:
                print(f"[OMNI-MIND] Warning: Could not load log, starting fresh: {e}")

        return OmniMindLog(project_name=self.project_name, last_updated=self._now())
    
    def save(self) -> None:
        """Save the current log to disk with journaling and periodic backups."""
        with self._lock:
            self.config_dir.mkdir(parents=True, exist_ok=True)

            # Update counts
            self.log.last_updated = self._now()
            self.log.total_tags = len(self.log.tags)
            self.log.total_resources = len(self.log.resources)
            self.log.total_relationships = sum(len(v) for v in self.log.tag_relationships.values())

            # Update cached aggregates
            self.update_cached_aggregates()

            # Create backup every 100 saves (approximately)
            import random
            if random.random() < 0.01:  # ~1% chance on each save
                self._create_backup()

            # Convert to dict and save
            log_dict = asdict(self.log)
            with self.log_path.open("w", encoding="utf-8") as f:
                json.dump(log_dict, f, indent=2, ensure_ascii=False)

            # Write journal entry
            self._write_journal_entry("save", {"timestamp": self.log.last_updated})
    
    def _auto_save(self) -> None:
        """Auto-save after each modification."""
        self.save()

    def _create_backup(self) -> None:
        """Create a timestamped backup of the current log."""
        if not self.log_path.exists():
            return

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.backup_dir / f"omni_mind_{timestamp}.json"

        try:
            with self.log_path.open("r", encoding="utf-8") as src:
                with backup_path.open("w", encoding="utf-8") as dst:
                    dst.write(src.read())
        except Exception as e:
            print(f"[OMNI-MIND] Warning: Could not create backup: {e}")

    def _write_journal_entry(self, operation: str, data: Dict[str, Any]) -> None:
        """Write an operation to the journal for recovery."""
        try:
            entry = {
                "timestamp": self._now(),
                "operation": operation,
                "data": data
            }

            with self.journal_path.open("a", encoding="utf-8") as f:
                json.dump(entry, f, ensure_ascii=False)
                f.write("\n")
        except Exception as e:
            print(f"[OMNI-MIND] Warning: Could not write journal entry: {e}")

    def get_backups(self) -> List[Path]:
        """Get list of available backups, sorted by date (newest first)."""
        if not self.backup_dir.exists():
            return []

        backups = sorted(self.backup_dir.glob("omni_mind_*.json"), reverse=True)
        return backups

    def restore_from_backup(self, backup_path: Path) -> bool:
        """Restore the log from a backup file.

        Args:
            backup_path: Path to the backup file

        Returns:
            True if restoration was successful
        """
        if not backup_path.exists():
            print(f"[OMNI-MIND] Backup not found: {backup_path}")
            return False

        try:
            with backup_path.open("r", encoding="utf-8") as f:
                data = json.load(f)

            # Create backup of current state before restoring
            self._create_backup()

            # Restore
            self.log = OmniMindLog(
                project_name=data.get("project_name", self.project_name),
                last_updated=data.get("last_updated", ""),
                total_tags=data.get("total_tags", 0),
                total_resources=data.get("total_resources", 0),
                total_relationships=data.get("total_relationships", 0),
                tags=data.get("tags", {}),
                resources=data.get("resources", {}),
                tag_relationships=data.get("tag_relationships", {}),
                tag_relationships_weighted=data.get("tag_relationships_weighted", {}),
                resource_dependencies=data.get("resource_dependencies", {}),
                tag_to_frames=data.get("tag_to_frames", {}),
                frame_to_tags=data.get("frame_to_tags", {}),
                cached_aggregates=data.get("cached_aggregates", {}),
                tag_registry=data.get("tag_registry", {})
            )

            self.save()
            print(f"[OMNI-MIND] Restored from backup: {backup_path}")
            return True
        except Exception as e:
            print(f"[OMNI-MIND] Error restoring from backup: {e}")
            return False

    # ─────────────────────────────────────────────────────────────────────
    #  TAG TRACKING
    # ─────────────────────────────────────────────────────────────────────

    def register_tag_mention(
        self,
        tag_name: str,
        source: str,
        context: str = "unknown",
        tag_type: str = None,
        reference_path: str = None,
        frame_id: str = None,
        scene: str = None,
        line_range: str = None
    ) -> None:
        """Register a tag mention from any source.

        Args:
            tag_name: The tag name (e.g., "MARCUS", "LOC_OFFICE")
            source: Where this mention came from (file path, function name, etc.)
            context: Type of context (prompt, script, config, generation, etc.)
            tag_type: Optional type override (character, location, prop, brand, style)
            reference_path: Optional path to reference image/file
            frame_id: Optional frame ID (e.g., "1.1", "1.1a") for frame-aware lookups
            scene: Optional scene name/number for context slicing
            line_range: Optional line range (e.g., "45-67") for precise location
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
                    "related_tags_weighted": {},
                    "reference_path": reference_path,
                    "canonical_name": None
                }

            tag_entry = self.log.tags[tag_name]
            tag_entry["last_updated"] = now
            tag_entry["mention_count"] += 1

            mention = {
                "source": source,
                "context": context,
                "timestamp": now
            }
            # Add optional frame metadata
            if frame_id:
                mention["frame_id"] = frame_id
            if scene:
                mention["scene"] = scene
            if line_range:
                mention["line_range"] = line_range

            tag_entry["mentions"].append(mention)

            if reference_path and not tag_entry.get("reference_path"):
                tag_entry["reference_path"] = reference_path

            # Update frame-to-tag index
            if frame_id:
                if frame_id not in self.log.frame_to_tags:
                    self.log.frame_to_tags[frame_id] = []
                if tag_name not in self.log.frame_to_tags[frame_id]:
                    self.log.frame_to_tags[frame_id].append(tag_name)

                if tag_name not in self.log.tag_to_frames:
                    self.log.tag_to_frames[tag_name] = []
                if frame_id not in self.log.tag_to_frames[tag_name]:
                    self.log.tag_to_frames[tag_name].append(frame_id)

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
        """Update tag relationships based on co-occurrence with weighted counts."""
        with self._lock:
            tags = [t.upper().strip("[]") for t in tags]

            for tag in tags:
                if tag not in self.log.tag_relationships:
                    self.log.tag_relationships[tag] = []
                if tag not in self.log.tag_relationships_weighted:
                    self.log.tag_relationships_weighted[tag] = {}

                for other_tag in tags:
                    if other_tag != tag:
                        # Update unweighted list
                        if other_tag not in self.log.tag_relationships[tag]:
                            self.log.tag_relationships[tag].append(other_tag)

                        # Update weighted count
                        self.log.tag_relationships_weighted[tag][other_tag] = \
                            self.log.tag_relationships_weighted[tag].get(other_tag, 0) + 1

                # Also update the tag entry's related_tags with weights
                if tag in self.log.tags:
                    if "related_tags_weighted" not in self.log.tags[tag]:
                        self.log.tags[tag]["related_tags_weighted"] = {}

                    for other_tag in tags:
                        if other_tag != tag:
                            if other_tag not in self.log.tags[tag]["related_tags"]:
                                self.log.tags[tag]["related_tags"].append(other_tag)

                            self.log.tags[tag]["related_tags_weighted"][other_tag] = \
                                self.log.tags[tag]["related_tags_weighted"].get(other_tag, 0) + 1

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

    def find_related(self, tag_name: str, sort_by_strength: bool = True) -> Dict[str, Any]:
        """Find all resources and tags related to a given tag.

        Args:
            tag_name: The tag to search for
            sort_by_strength: If True, sort related tags by co-occurrence count

        Returns:
            Dict with 'resources', 'related_tags', 'mentions', 'related_tags_weighted'
        """
        tag_name = tag_name.upper().strip("[]")

        if tag_name not in self.log.tags:
            return {"resources": [], "related_tags": [], "mentions": [], "related_tags_weighted": {}}

        tag_entry = self.log.tags[tag_name]
        related_tags = tag_entry.get("related_tags", [])
        related_tags_weighted = tag_entry.get("related_tags_weighted", {})

        # Sort by strength if requested
        if sort_by_strength and related_tags_weighted:
            related_tags = sorted(
                related_tags,
                key=lambda t: related_tags_weighted.get(t, 0),
                reverse=True
            )

        return {
            "resources": tag_entry.get("resources", []),
            "related_tags": related_tags,
            "related_tags_weighted": related_tags_weighted,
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

    def get_affected_resources(self, tag_name: str, include_lineage: bool = True) -> Dict[str, Any]:
        """Get all resources that would be affected if a tag changes.

        This includes direct resources and resources that depend on them.

        Args:
            tag_name: The tag to check
            include_lineage: If True, return dependency chains

        Returns:
            Dict with 'direct', 'transitive', 'lineage' (if include_lineage=True)
        """
        tag_name = tag_name.upper().strip("[]")
        direct = set()
        transitive = set()
        lineage = {}  # resource -> [dependency_chain]

        # Direct resources
        if tag_name in self.log.tags:
            direct = set(self.log.tags[tag_name].get("resources", []))

            # Find resources that depend on these (transitive)
            if include_lineage:
                for res_id, deps in self.log.resource_dependencies.items():
                    if any(d in direct for d in deps):
                        transitive.add(res_id)
                        # Build lineage chain
                        lineage[res_id] = [d for d in deps if d in direct]
            else:
                for res_id, deps in self.log.resource_dependencies.items():
                    if any(d in direct for d in deps):
                        transitive.add(res_id)

        result = {
            "direct": list(direct),
            "transitive": list(transitive),
            "total": len(direct) + len(transitive)
        }

        if include_lineage:
            result["lineage"] = lineage

        return result

    def find_tags_by_frame(self, frame_id: str) -> List[str]:
        """Find all tags mentioned in a specific frame.

        Args:
            frame_id: The frame ID (e.g., "1.1", "1.1a")

        Returns:
            List of tag names in that frame
        """
        return self.log.frame_to_tags.get(frame_id, [])

    def find_frames_by_tag(self, tag_name: str) -> List[str]:
        """Find all frames where a tag is mentioned.

        Args:
            tag_name: The tag to search for

        Returns:
            List of frame IDs containing this tag
        """
        tag_name = tag_name.upper().strip("[]")
        return self.log.tag_to_frames.get(tag_name, [])

    def search_tags(self, query: str = "", tag_type: str = None, mode: str = "substring") -> List[Dict[str, Any]]:
        """Search for tags with multiple search modes.

        Args:
            query: Search query (empty to list all)
            tag_type: Optional type filter (character, location, etc.)
            mode: Search mode - "substring", "prefix", or "regex"

        Returns:
            List of matching tags with metadata and recent mentions
        """
        import re

        results = []
        query_lower = query.lower() if query else ""

        for tag_name, tag_data in self.log.tags.items():
            # Filter by type if specified
            if tag_type and tag_data.get("tag_type") != tag_type:
                continue

            # Filter by query based on mode
            if query:
                if mode == "substring":
                    if query_lower not in tag_name.lower():
                        continue
                elif mode == "prefix":
                    if not tag_name.lower().startswith(query_lower):
                        continue
                elif mode == "regex":
                    try:
                        if not re.search(query, tag_name, re.IGNORECASE):
                            continue
                    except re.error:
                        continue

            # Get recent mentions (last 3)
            mentions = tag_data.get("mentions", [])
            recent_mentions = mentions[-3:] if mentions else []

            results.append({
                "tag": tag_name,
                "type": tag_data.get("tag_type", "unknown"),
                "mention_count": tag_data.get("mention_count", 0),
                "resource_count": len(tag_data.get("resources", [])),
                "related_tags": tag_data.get("related_tags", [])[:5],
                "related_tags_weighted": tag_data.get("related_tags_weighted", {}),
                "recent_mentions": recent_mentions,
                "first_seen": tag_data.get("first_seen"),
                "last_updated": tag_data.get("last_updated")
            })

        # Sort by mention count (most mentioned first)
        results.sort(key=lambda x: x["mention_count"], reverse=True)

        return results

    def register_tag_alias(self, canonical: str, alias: str, human_name: str = None) -> None:
        """Register a tag alias and canonical form.

        Args:
            canonical: The canonical form of the tag (e.g., "CHAR_MARCUS")
            alias: An alias for this tag (e.g., "MARCUS")
            human_name: Optional human-readable name (e.g., "Marcus")
        """
        canonical = canonical.upper().strip("[]")
        alias = alias.upper().strip("[]")

        with self._lock:
            if canonical not in self.log.tag_registry:
                self.log.tag_registry[canonical] = {
                    "canonical": canonical,
                    "aliases": [],
                    "human_name": human_name or canonical
                }

            registry_entry = self.log.tag_registry[canonical]
            if alias not in registry_entry["aliases"]:
                registry_entry["aliases"].append(alias)

            if human_name:
                registry_entry["human_name"] = human_name

            # Mark alias tags with canonical reference
            if alias in self.log.tags:
                self.log.tags[alias]["canonical_name"] = canonical

        self._auto_save()

    def resolve_tag_alias(self, tag: str) -> str:
        """Resolve a tag to its canonical form.

        Args:
            tag: The tag to resolve (may be an alias)

        Returns:
            The canonical form of the tag
        """
        tag = tag.upper().strip("[]")

        # Check if this tag is an alias
        for canonical, registry_entry in self.log.tag_registry.items():
            if tag in registry_entry.get("aliases", []):
                return canonical

        # Check if tag has canonical_name set
        if tag in self.log.tags and self.log.tags[tag].get("canonical_name"):
            return self.log.tags[tag]["canonical_name"]

        # Return as-is if no alias found
        return tag

    def get_tag_registry(self) -> Dict[str, Dict[str, Any]]:
        """Get the complete tag registry."""
        return self.log.tag_registry.copy()

    def update_cached_aggregates(self) -> None:
        """Update cached aggregates for faster summary queries.

        Note: This method assumes the lock is already held by the caller.
        """
        # Calculate top tags
        top_tags = sorted(
            [(name, data.get("mention_count", 0)) for name, data in self.log.tags.items()],
            key=lambda x: x[1],
            reverse=True
        )[:10]

        # Calculate tags by type
        tags_by_type = {}
        for tag_data in self.log.tags.values():
            t = tag_data.get("tag_type", "unknown")
            tags_by_type[t] = tags_by_type.get(t, 0) + 1

        # Calculate resource types
        resource_types = {}
        for res_data in self.log.resources.values():
            rt = res_data.get("resource_type", "unknown")
            resource_types[rt] = resource_types.get(rt, 0) + 1

        self.log.cached_aggregates = {
            "top_tags": [{"tag": t[0], "mentions": t[1]} for t in top_tags],
            "tags_by_type": tags_by_type,
            "resource_types": resource_types,
            "last_updated": self._now()
        }

    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of the omni-mind state using cached aggregates."""
        # Update cache if empty
        if not self.log.cached_aggregates:
            self.update_cached_aggregates()

        return {
            "project_name": self.log.project_name,
            "last_updated": self.log.last_updated,
            "total_tags": len(self.log.tags),
            "total_resources": len(self.log.resources),
            "total_relationships": sum(len(v) for v in self.log.tag_relationships.values()),
            "tags_by_type": self.log.cached_aggregates.get("tags_by_type", {}),
            "top_tags": self.log.cached_aggregates.get("top_tags", []),
            "resource_types": self.log.cached_aggregates.get("resource_types", {})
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

    # 3. Scan Storyboard_Prompts.txt with frame-aware parsing
    if config.storyboard_prompts_path.exists():
        if verbose:
            print(f"  Scanning Storyboard_Prompts.txt...")
        try:
            content = config.storyboard_prompts_path.read_text(encoding="utf-8")

            # Parse frame structure (e.g., "## 1.1" or "### 1.1a")
            frame_pattern = re.compile(r'^#+\s+(\d+\.\d+[a-z]?)', re.MULTILINE)

            # Find all tags in the file
            tags_found = tag_pattern.findall(content)
            unique_tags = list(set(tags_found))

            # Extract frame IDs and their tag mentions
            frame_matches = list(frame_pattern.finditer(content))
            for i, match in enumerate(frame_matches):
                frame_id = match.group(1)
                frame_start = match.start()
                frame_end = frame_matches[i + 1].start() if i + 1 < len(frame_matches) else len(content)
                frame_content = content[frame_start:frame_end]

                # Find tags in this frame
                frame_tags = tag_pattern.findall(frame_content)
                for tag in set(frame_tags):
                    mind.register_tag_mention(
                        tag,
                        source="Storyboard_Prompts.txt",
                        context="storyboard_prompt",
                        frame_id=frame_id
                    )

            for tag in unique_tags:
                # Register overall mention if not already done
                if tag not in mind.log.tags:
                    mind.register_tag_mention(
                        tag,
                        source="Storyboard_Prompts.txt",
                        context="storyboard_prompt"
                    )

            if verbose:
                print(f"    Found {len(unique_tags)} unique tags in {len(frame_matches)} frames")
        except Exception as e:
            if verbose:
                print(f"    Warning: Could not parse Storyboard_Prompts.txt: {e}")

    # 4. Scan output images with frame ID extraction
    if config.storyboard_images_dir.exists():
        if verbose:
            print(f"  Scanning storyboard_images/...")

        image_extensions = {".png", ".jpg", ".jpeg", ".webp"}
        frame_id_pattern = re.compile(r'(\d+\.\d+[a-z]?)', re.IGNORECASE)

        for img_path in config.storyboard_images_dir.iterdir():
            if img_path.suffix.lower() in image_extensions:
                # Try to extract tags from filename
                filename = img_path.stem.upper()
                tags_in_name = tag_pattern.findall(filename)

                # Try to extract frame ID from filename
                frame_id_match = frame_id_pattern.search(filename)
                frame_id = frame_id_match.group(1) if frame_id_match else None

                # Register resource with frame metadata
                metadata = {}
                if frame_id:
                    metadata["frame_id"] = frame_id

                mind.register_resource(
                    resource_id=img_path.name,
                    tags=tags_in_name,
                    resource_type="storyboard_image",
                    path=str(img_path),
                    source_operation="storyboard_generation",
                    metadata=metadata
                )

                # Register frame-to-resource mapping
                if frame_id:
                    for tag in tags_in_name:
                        mind.register_tag_mention(
                            tag,
                            source=f"storyboard_images/{img_path.name}",
                            context="storyboard_image",
                            frame_id=frame_id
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
