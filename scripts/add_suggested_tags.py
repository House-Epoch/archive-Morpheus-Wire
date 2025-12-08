#!/usr/bin/env python3
"""Add suggested tags to a project's character_config.json.

Writers can use this script to suggest new tags for world-building context.
These tags are stored in the config even if not yet parsed/used in generation.

Usage:
    python scripts/add_suggested_tags.py <project_name> [--interactive]
    python scripts/add_suggested_tags.py Orchids_Gamble --interactive
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, Optional

def load_config(config_path: Path) -> Dict:
    """Load character config from JSON."""
    if not config_path.exists():
        print(f"[ERROR] Config not found: {config_path}")
        return None
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"[ERROR] Failed to load config: {e}")
        return None

def save_config(config_path: Path, config: Dict) -> bool:
    """Save character config to JSON."""
    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"[ERROR] Failed to save config: {e}")
        return False

def add_tag(config: Dict, tag_name: str, description: str, 
            suggested_by: str = "writer", status: str = "pending") -> bool:
    """Add a suggested tag to config."""
    if not config:
        return False
    
    # Initialize suggested_tags if needed
    if "suggested_tags" not in config:
        config["suggested_tags"] = {
            "_comment": "Writer-suggested tags for world-building context",
            "_status_values": ["pending", "approved", "rejected", "implemented"]
        }
    
    # Don't overwrite metadata
    if tag_name.startswith("_"):
        print(f"[ERROR] Tag names cannot start with underscore: {tag_name}")
        return False
    
    # Add the tag
    config["suggested_tags"][tag_name] = {
        "description": description,
        "suggested_by": suggested_by,
        "date_added": datetime.now().isoformat(),
        "status": status
    }
    
    print(f"[OK] Added suggested tag: {tag_name}")
    return True

def interactive_mode(config_path: Path):
    """Interactive mode for adding tags."""
    config = load_config(config_path)
    if not config:
        return
    
    print("\n" + "="*60)
    print("  SUGGESTED TAGS - INTERACTIVE MODE")
    print("="*60)
    print("\nAdd tags for world-building context.")
    print("These are stored for reference even if not yet used in generation.\n")
    
    while True:
        tag_name = input("Tag name (e.g., PROP_LANTERN, STYLE_MYSTICAL) [or 'done']: ").strip()
        if tag_name.lower() == 'done':
            break
        
        if not tag_name:
            print("[SKIP] Empty tag name")
            continue
        
        description = input("Description: ").strip()
        if not description:
            print("[SKIP] Empty description")
            continue
        
        status = input("Status [pending/approved/rejected/implemented] (default: pending): ").strip()
        if not status:
            status = "pending"
        elif status not in ["pending", "approved", "rejected", "implemented"]:
            print(f"[WARN] Invalid status '{status}', using 'pending'")
            status = "pending"
        
        if add_tag(config, tag_name, description, status=status):
            print()
    
    if save_config(config_path, config):
        print("\n[SUCCESS] Config saved!")
    else:
        print("\n[ERROR] Failed to save config")

def main():
    if len(sys.argv) < 2:
        print("Usage: python add_suggested_tags.py <project_name> [--interactive]")
        print("Example: python add_suggested_tags.py Orchids_Gamble --interactive")
        sys.exit(1)
    
    project_name = sys.argv[1]
    interactive = "--interactive" in sys.argv
    
    # Find project config
    project_root = Path("projects") / project_name
    config_path = project_root / "config" / "character_config.json"
    
    if not config_path.exists():
        print(f"[ERROR] Project not found: {project_root}")
        sys.exit(1)
    
    if interactive:
        interactive_mode(config_path)
    else:
        print(f"[INFO] Config path: {config_path}")
        print("[INFO] Use --interactive flag for interactive mode")

if __name__ == "__main__":
    main()

