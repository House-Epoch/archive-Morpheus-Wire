#!/usr/bin/env python3
"""
Project Initialization Script - Creates standardized folder structure.

Creates the standard project structure:
    projects/{project_name}/
    ├── inputs/
    │   ├── characters/       # Character reference images
    │   ├── props/            # Prop reference images
    │   ├── environment/      # Environment reference images
    │   └── script/           # Script, storyboard prompts, shot lists
    ├── output/               # Generated content
    │   ├── storyboard_images/
    │   │   └── iterations/
    │   ├── archived_storyboards/  # Previous generations
    │   └── logs/
    └── config/               # Configuration files

Usage:
    python init_project.py                    # Interactive mode
    python init_project.py "Project Name"     # Quick create with name only
    python init_project.py "Project Name" --characters CHAR1 CHAR2 --environments ENV1
"""

import os
import json
import argparse
import sys
from datetime import datetime
from pathlib import Path

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))


def clear_screen():
    """Clear terminal screen."""
    os.system('cls' if os.name == 'nt' else 'clear')


def find_workspace_root() -> Path:
    """Find the workspace root (contains projects/ folder)."""
    current = Path(__file__).resolve().parent
    for _ in range(10):
        if (current / "projects").is_dir():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent
    # Create projects folder if it doesn't exist
    scripts_parent = Path(__file__).resolve().parent.parent
    projects_dir = scripts_parent / "projects"
    projects_dir.mkdir(exist_ok=True)
    return scripts_parent


class ProjectScaffolder:
    """Creates and manages project structures."""

    def __init__(self, project_name: str):
        self.project_name = self._sanitize_name(project_name)
        self.workspace_root = find_workspace_root()
        self.projects_dir = self.workspace_root / "projects"
        self.project_root = self.projects_dir / self.project_name
        self.created_at = datetime.now().isoformat()

    def _sanitize_name(self, name: str) -> str:
        """Convert project name to valid folder name."""
        sanitized = name.replace(" ", "_")
        sanitized = "".join(c for c in sanitized if c.isalnum() or c in "_-")
        return sanitized

    def create_structure(self, characters: list = None, environments: list = None,
                         props: list = None, include_demo: bool = True) -> dict:
        """Create the project folder structure.

        Args:
            characters: List of character names to create folders for
            environments: List of environment names to create folders for
            props: List of prop names to create folders for
            include_demo: If True, creates demo folders showing naming conventions
        """

        characters = characters or []
        environments = environments or []
        props = props or []

        # Core folder structure
        core_folders = [
            self.project_root,
            self.project_root / "inputs" / "characters",
            self.project_root / "inputs" / "props",
            self.project_root / "inputs" / "environment",
            self.project_root / "inputs" / "script",
            self.project_root / "inputs" / "style_reference_moodboard",
            self.project_root / "inputs" / "branding" / "logo",
            self.project_root / "inputs" / "branding" / "logo_variations",
            self.project_root / "inputs" / "branding" / "products",
            self.project_root / "output" / "storyboard_images" / "iterations",
            self.project_root / "output" / "archived_storyboards",
            self.project_root / "output" / "logs",
            self.project_root / "config",
        ]

        # Add demo folders to show naming conventions
        if include_demo and not characters and not environments and not props:
            demo_chars = ["_DEMO_hero_name", "_DEMO_sidekick_name"]
            demo_envs = ["_DEMO_location_name"]
            demo_props = ["_DEMO_item_name"]

            for char in demo_chars:
                core_folders.append(self.project_root / "inputs" / "characters" / char)
            for env in demo_envs:
                core_folders.append(self.project_root / "inputs" / "environment" / env)
            for prop in demo_props:
                core_folders.append(self.project_root / "inputs" / "props" / prop)

        # Create character folders
        for char in characters:
            char_folder = self.project_root / "inputs" / "characters" / self._sanitize_name(char)
            core_folders.append(char_folder)

        # Create environment folders
        for env in environments:
            env_folder = self.project_root / "inputs" / "environment" / self._sanitize_name(env)
            core_folders.append(env_folder)

        # Create prop folders
        for prop in props:
            prop_folder = self.project_root / "inputs" / "props" / self._sanitize_name(prop)
            core_folders.append(prop_folder)

        # Create all folders
        for folder in core_folders:
            folder.mkdir(parents=True, exist_ok=True)

        # Create template files
        self._create_config_template(characters, environments, props)
        self._create_script_templates()

        # Create demo README files if demo folders were created
        if include_demo and not characters and not environments and not props:
            self._create_demo_readme_files()

        return {
            "status": "success",
            "root": str(self.project_root),
            "characters": len(characters),
            "environments": len(environments),
            "props": len(props),
            "demo_folders": include_demo and not characters and not environments and not props
        }
    
    def _create_file(self, path: Path, content: str):
        """Write content to file."""
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)

    def _create_config_template(self, characters: list, environments: list, props: list):
        """Create character_config.json template."""

        config = {
            "_comment": "Character configuration - run character_labeler.py to auto-populate",
            "_last_updated": self.created_at,
            "characters": {},
            "tag_aliases": {}
        }

        # Add placeholder entries for characters
        for char in characters:
            char_id = self._sanitize_name(char).lower()
            config["characters"][char_id] = {
                "name": char,
                "full_name": char,
                "tags": [char_id.upper()],
                "style": "photorealistic",
                "style_notes": "",
                "description": f"{char} - add reference image and run character_labeler.py",
                "reference_image": f"{char_id}/reference.jpg",
                "labeled_image": None,
                "analysis": None
            }
            config["tag_aliases"][char_id.upper()] = char_id

        # Add placeholder entries for environments
        for env in environments:
            env_id = self._sanitize_name(env).lower()
            config["characters"][env_id] = {
                "name": env,
                "full_name": f"{env} (Environment)",
                "tags": [env_id.upper()],
                "style": "environment",
                "style_notes": "",
                "description": f"{env} - add reference image and run character_labeler.py",
                "reference_image": f"{env_id}/reference.jpg",
                "labeled_image": None,
                "analysis": None
            }
            config["tag_aliases"][env_id.upper()] = env_id

        self._create_file(
            self.project_root / "config" / "character_config.json",
            json.dumps(config, indent=2)
        )

        # Create .env template
        self._create_file(
            self.project_root / "config" / ".env",
            "# API Keys\nGEMINI_API_KEY=your_api_key_here\n"
        )

    def _create_script_templates(self):
        """Create script folder templates."""

        script_path = self.project_root / "inputs" / "script"

        # Storyboard_Prompts.txt template
        self._create_file(script_path / "Storyboard_Prompts.txt", f"""# {self.project_name} - Storyboard Prompts
# Format: SHOT X.Y | Title
# Prompt: [description with [CHARACTER_TAG] markers]
# Aspect Ratio: 16:9

SHOT 1.1 | Opening Scene
Prompt:
[Describe the opening shot here. Use [CHARACTER_TAG] to reference characters.]
Aspect Ratio: 16:9

SHOT 1.2 | Second Shot
Prompt:
[Describe the second shot here.]
Aspect Ratio: 16:9
""")

        # Shot_List.txt template
        self._create_file(script_path / "Shot_List.txt", f"""# {self.project_name} - Shot List

## Scene 1: [Scene Title]
1.1 - [Shot description]
1.2 - [Shot description]

## Scene 2: [Scene Title]
2.1 - [Shot description]
2.2 - [Shot description]
""")

        # Character_Guide.txt template
        self._create_file(script_path / "Character_Guide.txt", f"""# {self.project_name} - Character Guide

## Main Characters

### [Character Name]
- Role: [protagonist/antagonist/supporting]
- Visual Style: [photorealistic/2d_animation/stylized]
- Key Traits: [list key visual and personality traits]
- Reference: characters/[character_folder]/reference.jpg
""")

    def _create_demo_readme_files(self):
        """Create README files in demo folders explaining naming conventions."""

        # Character demo README
        char_demo = self.project_root / "inputs" / "characters" / "_DEMO_hero_name"
        self._create_file(char_demo / "README.txt", """CHARACTER FOLDER NAMING GUIDE
=============================

This is a DEMO folder - delete it when you add your own characters.

HOW TO NAME CHARACTER FOLDERS:
------------------------------
Use lowercase with underscores. Examples:
  - john_smith
  - detective_jane
  - robot_companion
  - mysterious_stranger

WHAT TO PUT IN EACH FOLDER:
---------------------------
1. reference.jpg (or .png) - Main reference image
2. Additional reference images for different angles/expressions
3. The character_labeler.py will analyze these automatically

EXAMPLE:
--------
  characters/
  ├── john_smith/
  │   ├── reference.jpg      <- Main image
  │   ├── side_view.jpg      <- Optional
  │   └── expression_angry.jpg
  └── robot_companion/
      └── reference.png

After adding images, run: python scripts/character_labeler.py
""")

        # Environment demo README
        env_demo = self.project_root / "inputs" / "environment" / "_DEMO_location_name"
        self._create_file(env_demo / "README.txt", """ENVIRONMENT FOLDER NAMING GUIDE
================================

This is a DEMO folder - delete it when you add your own environments.

HOW TO NAME ENVIRONMENT FOLDERS:
--------------------------------
Use lowercase with underscores. Examples:
  - dark_forest
  - city_rooftop
  - spaceship_interior
  - medieval_castle

WHAT TO PUT IN EACH FOLDER:
---------------------------
1. reference.jpg (or .png) - Main reference image
2. Additional reference images for different lighting/angles

EXAMPLE:
--------
  environment/
  ├── dark_forest/
  │   ├── reference.jpg
  │   └── night_version.jpg
  └── city_rooftop/
      └── reference.png
""")

        # Props demo README
        prop_demo = self.project_root / "inputs" / "props" / "_DEMO_item_name"
        self._create_file(prop_demo / "README.txt", """PROPS FOLDER NAMING GUIDE
==========================

This is a DEMO folder - delete it when you add your own props.

HOW TO NAME PROP FOLDERS:
-------------------------
Use lowercase with underscores. Examples:
  - magic_sword
  - ancient_book
  - hover_car
  - mysterious_artifact

WHAT TO PUT IN EACH FOLDER:
---------------------------
1. reference.jpg (or .png) - Main reference image
2. Additional reference images for different angles

EXAMPLE:
--------
  props/
  ├── magic_sword/
  │   └── reference.jpg
  └── ancient_book/
      ├── reference.jpg
      └── open_pages.jpg
""")

        # Style Reference Moodboard README
        style_folder = self.project_root / "inputs" / "style_reference_moodboard"
        self._create_file(style_folder / "README.txt", """STYLE REFERENCE MOODBOARD
==========================

This folder is OPTIONAL - it activates when you add images.

PURPOSE:
--------
Add reference images that define the overall visual style, mood,
and aesthetic of your project. These are NOT characters or locations,
but style guides that influence the entire storyboard.

WHEN POPULATED:
---------------
Images in this folder are automatically tagged as [STYLE_MOOD_REFERENCE]
and included in generation requests to maintain visual consistency.

WHAT TO ADD:
------------
  - Art style references (e.g., anime, noir, watercolor)
  - Color palette examples
  - Lighting/atmosphere references
  - Texture and material samples
  - Compositional style guides

EXAMPLE:
--------
  style_reference_moodboard/
  ├── color_palette.jpg
  ├── lighting_reference.png
  ├── art_style_example.jpg
  └── mood_atmosphere.png

TAG USAGE IN PROMPTS:
---------------------
Use [STYLE_MOOD_REFERENCE] in your storyboard prompts to explicitly
invoke these style references. They are also auto-included when present.
""")

        # Branding folder READMEs
        branding_logo = self.project_root / "inputs" / "branding" / "logo"
        self._create_file(branding_logo / "README.txt", """BRANDING - LOGO
================

This folder is OPTIONAL - it activates when you add images.

PURPOSE:
--------
Add your primary logo files here. These will be tagged as
[BRAND_LOGO] for use in storyboard shots requiring brand presence.

WHAT TO ADD:
------------
  - Primary logo (PNG with transparency preferred)
  - Logo on dark background variant
  - Logo on light background variant

EXAMPLE:
--------
  branding/logo/
  ├── logo_primary.png
  ├── logo_on_dark.png
  └── logo_on_light.png

TAG USAGE:
----------
Use [BRAND_LOGO] in prompts where the logo should appear.
""")

        branding_variations = self.project_root / "inputs" / "branding" / "logo_variations"
        self._create_file(branding_variations / "README.txt", """BRANDING - LOGO VARIATIONS
===========================

This folder is OPTIONAL - it activates when you add images.

PURPOSE:
--------
Add logo variations, icons, and alternate brand marks here.
Tagged as [BRAND_LOGO_VAR] for secondary brand appearances.

WHAT TO ADD:
------------
  - Icon/favicon versions
  - Horizontal/vertical lockups
  - Monochrome versions
  - Animated logo frames
  - Sub-brand logos

EXAMPLE:
--------
  branding/logo_variations/
  ├── icon_square.png
  ├── logo_horizontal.png
  ├── logo_monochrome.png
  └── sub_brand_mark.png

TAG USAGE:
----------
Use [BRAND_LOGO_VAR] in prompts for variation appearances.
""")

        branding_products = self.project_root / "inputs" / "branding" / "products"
        self._create_file(branding_products / "README.txt", """BRANDING - PRODUCTS
====================

This folder is OPTIONAL - it activates when you add images.

PURPOSE:
--------
Add product imagery, app screenshots, or branded assets here.
Tagged as [BRAND_PRODUCT] for product placement in shots.

WHAT TO ADD:
------------
  - Product photos
  - App/software screenshots
  - Branded merchandise
  - Packaging designs
  - UI mockups

EXAMPLE:
--------
  branding/products/
  ├── app_screenshot.png
  ├── product_hero.jpg
  ├── packaging_front.png
  └── merchandise_tshirt.jpg

TAG USAGE:
----------
Use [BRAND_PRODUCT] in prompts where products should appear.
""")


def interactive_mode():
    """Interactive project creation - asks for project name and creates structure."""
    clear_screen()

    print()
    print("=" * 60)
    print("  PROMETHEUS DIRECTOR - New Project Setup")
    print("=" * 60)
    print()
    print("  This will create a new project with the standard folder")
    print("  structure and demo folders showing naming conventions.")
    print()
    print("  You can add characters/environments manually later, or")
    print("  they will be created automatically when you ingest a script.")
    print()
    print("-" * 60)
    print()

    # Get project name
    name = input("  Enter project name (or 'q' to quit): ").strip()

    if not name or name.lower() == 'q':
        print("\n  [CANCELLED] No project created.")
        return

    # Create scaffolder to check if exists
    scaffolder = ProjectScaffolder(name)

    # Show sanitized name if different
    if scaffolder.project_name != name:
        print(f"\n  [INFO] Folder name will be: {scaffolder.project_name}")

    # Check if already exists
    if scaffolder.project_root.exists():
        print(f"\n  [ERROR] Project '{scaffolder.project_name}' already exists!")
        print(f"  Location: {scaffolder.project_root}")
        return

    print()
    print("-" * 60)
    print()
    print("  Creating project structure...")
    print()

    # Create the structure with demo folders
    result = scaffolder.create_structure(include_demo=True)

    # Show success message with folder tree
    print()
    print("=" * 60)
    print("  ✓ PROJECT CREATED SUCCESSFULLY!")
    print("=" * 60)
    print()
    print(f"  Location: {result['root']}")
    print()
    print("  Folder Structure:")
    print("  -----------------")
    print(f"  {scaffolder.project_name}/")
    print(f"  ├── inputs/")
    print(f"  │   ├── characters/")
    print(f"  │   │   ├── _DEMO_hero_name/      <- Example folder (delete me)")
    print(f"  │   │   └── _DEMO_sidekick_name/  <- Example folder (delete me)")
    print(f"  │   ├── environment/")
    print(f"  │   │   └── _DEMO_location_name/  <- Example folder (delete me)")
    print(f"  │   ├── props/")
    print(f"  │   │   └── _DEMO_item_name/      <- Example folder (delete me)")
    print(f"  │   ├── script/")
    print(f"  │   │   ├── Storyboard_Prompts.txt")
    print(f"  │   │   ├── Shot_List.txt")
    print(f"  │   │   └── Character_Guide.txt")
    print(f"  │   ├── style_reference_moodboard/  <- Optional: add style refs")
    print(f"  │   │   └── README.txt               [STYLE_MOOD_REFERENCE]")
    print(f"  │   └── branding/")
    print(f"  │       ├── logo/                  <- Optional: primary logos")
    print(f"  │       │   └── README.txt           [BRAND_LOGO]")
    print(f"  │       ├── logo_variations/       <- Optional: logo variants")
    print(f"  │       │   └── README.txt           [BRAND_LOGO_VAR]")
    print(f"  │       └── products/              <- Optional: product images")
    print(f"  │           └── README.txt           [BRAND_PRODUCT]")
    print(f"  ├── output/")
    print(f"  │   ├── storyboard_images/")
    print(f"  │   │   └── iterations/")
    print(f"  │   ├── archived_storyboards/    <- Previous generations moved here")
    print(f"  │   └── logs/")
    print(f"  └── config/")
    print(f"      ├── character_config.json")
    print(f"      └── .env")
    print()
    print("-" * 60)
    print()
    print("  DEMO FOLDERS:")
    print("  The _DEMO_ folders contain README.txt files explaining")
    print("  how to name and populate your character/environment/prop")
    print("  folders. Delete them once you understand the structure.")
    print()
    print("  OPTIONAL FOLDERS:")
    print("  - style_reference_moodboard: Add images to set visual style")
    print("  - branding/logo: Add primary logo files")
    print("  - branding/logo_variations: Add logo variants/icons")
    print("  - branding/products: Add product imagery")
    print("  These activate automatically when you add images to them.")
    print()
    print("-" * 60)
    print()
    print("  NEXT STEPS:")
    print("  1. Check the _DEMO_ folders for naming conventions")
    print("  2. Add your reference images to character/environment folders")
    print("     OR use Story Manager to ingest a script (auto-creates folders)")
    print("  3. Run Character Labeler to analyze reference images")
    print("  4. Generate your storyboard!")
    print()
    print("=" * 60)


def main():
    """Entry point - interactive if no args, CLI if args provided."""

    # Check if running with arguments
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        # CLI mode with project name
        parser = argparse.ArgumentParser(
            description="Project Initialization - Create standardized project structure"
        )
        parser.add_argument("project_name", nargs="?", help="Name of the project")
        parser.add_argument("--characters", nargs="*", default=[], help="Character names")
        parser.add_argument("--environments", nargs="*", default=[], help="Environment names")
        parser.add_argument("--props", nargs="*", default=[], help="Prop names")

        args = parser.parse_args()

        if args.project_name:
            # Create scaffolder and build structure
            scaffolder = ProjectScaffolder(project_name=args.project_name)

            # Determine if we should include demo folders
            has_assets = args.characters or args.environments or args.props

            result = scaffolder.create_structure(
                characters=args.characters,
                environments=args.environments,
                props=args.props,
                include_demo=not has_assets  # Only include demo if no assets specified
            )

            print(f"\n✓ Project created: {result['root']}")
            print(f"  Characters: {result['characters']}")
            print(f"  Environments: {result['environments']}")
            print(f"  Props: {result['props']}")
            if result.get('demo_folders'):
                print(f"  Demo folders: Created (check _DEMO_ folders for naming guide)")
            print("\nNext steps:")
            print(f"  1. Add reference images to characters/ and environment/ folders")
            print(f"  2. Run: python scripts/character_labeler.py {scaffolder.project_name}")
            print(f"  3. Edit script/Storyboard_Prompts.txt with your shots")
            print(f"  4. Run: python scripts/generate_storyboard.py {scaffolder.project_name}")
        else:
            interactive_mode()
    else:
        # Interactive mode
        interactive_mode()


if __name__ == "__main__":
    main()
