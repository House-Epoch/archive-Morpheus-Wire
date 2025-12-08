#!/usr/bin/env python3
"""Test Omni-Mind integration with Prometheus Assistant."""

import unittest
from pathlib import Path
from omni_mind import OmniMind, get_omni_mind
from project_config import find_workspace_root


class TestOmniMindIntegration(unittest.TestCase):
    """Test Omni-Mind improvements integration."""

    def setUp(self):
        """Set up test fixtures."""
        self.workspace_root = find_workspace_root()
        self.project_name = "Tester"
        self.mind = OmniMind(self.project_name, self.workspace_root)

    def test_frame_aware_queries(self):
        """Test frame-aware query methods."""
        # Register a tag with frame metadata
        self.mind.register_tag_mention(
            "MARCUS",
            source="test.txt",
            context="character",
            frame_id="1.1",
            scene="opening"
        )
        
        # Test find_frames_by_tag
        frames = self.mind.find_frames_by_tag("MARCUS")
        self.assertIn("1.1", frames)
        
        # Test find_tags_by_frame
        tags = self.mind.find_tags_by_frame("1.1")
        self.assertIn("MARCUS", tags)

    def test_weighted_relationships(self):
        """Test weighted relationship tracking."""
        # Register multiple co-occurrences
        self.mind.register_tag_mention("MARCUS", "test.txt", "character")
        self.mind.register_tag_mention("LOC_OFFICE", "test.txt", "location")
        
        # Find related with strength sorting
        related = self.mind.find_related("MARCUS", sort_by_strength=True)
        self.assertIsNotNone(related)

    def test_search_modes(self):
        """Test advanced search modes."""
        # Register test tags
        self.mind.register_tag_mention("CHAR_MARCUS", "test.txt", "character")
        self.mind.register_tag_mention("CHAR_MEI", "test.txt", "character")
        
        # Test substring search
        results = self.mind.search_tags("CHAR", mode="substring")
        self.assertGreater(len(results), 0)
        
        # Test prefix search
        results = self.mind.search_tags("CHAR_", mode="prefix")
        self.assertGreater(len(results), 0)

    def test_cached_aggregates(self):
        """Test cached aggregates."""
        # Register some tags
        self.mind.register_tag_mention("MARCUS", "test.txt", "character")
        self.mind.register_tag_mention("LOC_OFFICE", "test.txt", "location")
        
        # Update aggregates
        self.mind.update_cached_aggregates()
        
        # Get summary using cache
        summary = self.mind.get_summary()
        self.assertIn("tags_by_type", summary)
        self.assertIn("top_tags", summary)

    def test_backup_and_restore(self):
        """Test backup and restore functionality."""
        # Register a tag
        self.mind.register_tag_mention("MARCUS", "test.txt", "character")
        self.mind.save()

        # Get backups (may be empty if no backups created yet)
        backups = self.mind.get_backups()
        # Just verify the method works without error
        self.assertIsInstance(backups, list)

    def test_tag_aliases(self):
        """Test tag alias registration and resolution."""
        # Register alias
        self.mind.register_tag_alias("CHAR_MARCUS", "MARCUS", "Marcus")
        
        # Resolve alias
        canonical = self.mind.resolve_tag_alias("MARCUS")
        self.assertEqual(canonical, "CHAR_MARCUS")
        
        # Get registry
        registry = self.mind.get_tag_registry()
        self.assertIn("CHAR_MARCUS", registry)


if __name__ == "__main__":
    unittest.main()

