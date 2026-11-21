#!/usr/bin/env python3
"""Prometheus UI - Terminal-based interface for the Prometheus creative system.

Two Core Systems:
  - Prometheus Writer (Init PW): Pitch → Story using Logos/Ethos/Pathos authorities
  - Prometheus Director (Init SI): Story → Visual Production Package

┌─────────────────────────────────────────────────────────────────┐
│                    PROJECT MANAGEMENT UI                         │
├─────────────────────────────────────────────────────────────────┤
│  [1] New Project          Create project with folder structure   │
│  [2] Open Project         Select existing project                │
│                                                                  │
│  PROJECT MENU:                                                   │
│  [1] Give Pitch           Input/edit creative pitch              │
│  [2] Prometheus Writer    Pitch → Story development              │
│  [3] Prometheus Director  Enhance prompts (12 dimensions)        │
│  [4] Storyboard Director  Generate images                        │
│  [5] View Status          Check project progress                 │
│  [6] Extract Characters   Scan prompts for tags & references     │
│  [7] Story Editor         Edit characters, scenes, or style      │
└─────────────────────────────────────────────────────────────────┘

Usage:
    python prometheus_ui.py
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Import Unicode utilities for safe console output
try:
    from unicode_utils import safe_print
except ImportError:
    # Fallback if unicode_utils not available
    safe_print = print

from project_config import (
    ProjectConfig, SeriesConfig, SeriesChildConfig,
    ProjectType, find_workspace_root, detect_project_type, list_all_projects
)
from llm_selector import (
    select_llm, get_llm_by_id, LLMConfig, LLM_REGISTRY, list_available_llms
)


# ============================================================================
#  CONSTANTS
# ============================================================================

VERSION = "2.0"
TITLE = "PROMETHEUS DIRECTOR"


# ============================================================================
#  TERMINAL UTILITIES
# ============================================================================

def clear_screen():
    """Clear the terminal screen."""
    os.system('cls' if os.name == 'nt' else 'clear')


def print_header(title: str = None, subtitle: str = None):
    """Print the Prometheus header with optional title and subtitle."""
    clear_screen()
    print("\n" + "═" * 70)
    print(r"""
    ██████╗ ██████╗  ██████╗ ███╗   ███╗███████╗████████╗██╗  ██╗███████╗██╗   ██╗███████╗
    ██╔══██╗██╔══██╗██╔═══██╗████╗ ████║██╔════╝╚══██╔══╝██║  ██║██╔════╝██║   ██║██╔════╝
    ██████╔╝██████╔╝██║   ██║██╔████╔██║█████╗     ██║   ███████║█████╗  ██║   ██║███████╗
    ██╔═══╝ ██╔══██╗██║   ██║██║╚██╔╝██║██╔══╝     ██║   ██╔══██║██╔══╝  ██║   ██║╚════██║
    ██║     ██║  ██║╚██████╔╝██║ ╚═╝ ██║███████╗   ██║   ██║  ██║███████╗╚██████╔╝███████║
    ╚═╝     ╚═╝  ╚═╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚══════╝ ╚═════╝ ╚══════╝
    """)
    header_text = title or TITLE
    print(f"{'':>20}{header_text} v{VERSION}")
    if subtitle:
        print(f"{'':>20}{subtitle}")
    print("═" * 70 + "\n")


def print_box(content: List[str], width: int = 66):
    """Print content in a box."""
    print("┌" + "─" * width + "┐")
    for line in content:
        padding = width - len(line)
        print(f"│ {line}{' ' * (padding - 1)}│")
    print("└" + "─" * width + "┘")


def print_menu(options: List[str], title: str = "Select an option:",
               show_back: bool = True, back_text: str = "Back / Exit"):
    """Print a numbered menu and return user selection."""
    print(f"\n  {title}\n")

    # Calculate max width for alignment
    max_len = max(len(opt) for opt in options) if options else 0

    for i, opt in enumerate(options, 1):
        print(f"    [{i}] {opt}")

    if show_back:
        print(f"\n    [0] {back_text}\n")
    else:
        print()

    while True:
        try:
            choice = input("  ▶ Enter choice: ").strip()
            if choice == "0" and show_back:
                return 0
            idx = int(choice)
            if 1 <= idx <= len(options):
                return idx
            print("    Invalid choice. Try again.")
        except ValueError:
            print("    Please enter a number.")


def get_input(prompt: str, default: str = "") -> str:
    """Get user input with optional default."""
    if default:
        result = input(f"  {prompt} [{default}]: ").strip()
        return result if result else default
    return input(f"  {prompt}: ").strip()


def confirm(prompt: str) -> bool:
    """Ask for yes/no confirmation."""
    response = input(f"  {prompt} (y/n): ").strip().lower()
    return response in ("y", "yes")


def print_status_line(label: str, status: str, status_type: str = "info"):
    """Print a status line with visual indicator.

    status_type: "success", "warning", "error", "info"
    """
    indicators = {
        "success": "✓",
        "warning": "◐",
        "error": "✗",
        "info": "○",
        "complete": "●"
    }
    indicator = indicators.get(status_type, "○")
    safe_print(f"    {indicator} {label}: {status}")


# ============================================================================
#  INGESTION STATUS
# ============================================================================

def get_ingestion_status(config) -> Tuple[str, str]:
    """Check ingestion status for a project.

    Returns:
        Tuple of (status_text, status_color)
        status_text: "UP TO DATE" or "CHANGES PENDING"
        status_color: "green" or "yellow"
    """
    # Check for pitch.md and STORY_DOCUMENT.md
    pitch_path = config.script_dir / "pitch.md"
    story_path = config.script_dir / "STORY_DOCUMENT.md"
    ingestion_log = config.script_dir / ".ingestion_timestamp"

    # If no ingestion log exists, changes are pending
    if not ingestion_log.exists():
        if pitch_path.exists() or story_path.exists():
            return ("CHANGES PENDING", "yellow")
        return ("NO CONTENT", "gray")

    # Get last ingestion time
    try:
        last_ingestion = float(ingestion_log.read_text().strip())
    except (ValueError, OSError):
        return ("CHANGES PENDING", "yellow")

    # Check if pitch or story document modified after ingestion
    for path in [pitch_path, story_path]:
        if path.exists():
            if path.stat().st_mtime > last_ingestion:
                return ("CHANGES PENDING", "yellow")

    return ("UP TO DATE", "green")


def mark_ingestion_complete(config):
    """Mark ingestion as complete by updating timestamp."""
    ingestion_log = config.script_dir / ".ingestion_timestamp"
    ingestion_log.write_text(str(datetime.now().timestamp()))


# ============================================================================
#  PROJECT CREATION
# ============================================================================

def create_single_project() -> Optional[ProjectConfig]:
    """Create a new single project."""
    print_header("NEW SINGLE PROJECT")

    name = get_input("Project name (use underscores for spaces)")
    if not name:
        print("Project name required.")
        return None

    # Sanitize name
    name = name.replace(" ", "_")

    root = find_workspace_root()
    project_dir = root / "projects" / name

    if project_dir.exists():
        print(f"Project '{name}' already exists.")
        return None

    # Create project structure
    project_dir.mkdir(parents=True)
    inputs_dir = project_dir / "inputs"

    for subdir in ["characters", "props", "environment", "script",
                   "style_reference_moodboard", "branding"]:
        (inputs_dir / subdir).mkdir(parents=True, exist_ok=True)

    (project_dir / "output").mkdir(exist_ok=True)
    (project_dir / "config").mkdir(exist_ok=True)

    print(f"\n✓ Created project: {name}")
    return ProjectConfig(name)


def create_series() -> Optional[SeriesConfig]:
    """Create a new series."""
    print_header("NEW SERIES")

    name = get_input("Series name (use underscores for spaces)")
    if not name:
        print("Series name required.")
        return None

    # Sanitize name
    name = name.replace(" ", "_")

    root = find_workspace_root()
    series_dir = root / "series" / name

    if series_dir.exists():
        print(f"Series '{name}' already exists.")
        return None

    # Create series structure
    series_dir.mkdir(parents=True)

    # Global inputs
    global_inputs = series_dir / "global_inputs"
    for subdir in ["characters", "props", "environment",
                   "style_reference_moodboard", "branding"]:
        (global_inputs / subdir).mkdir(parents=True, exist_ok=True)

    # Projects and config
    (series_dir / "projects").mkdir(exist_ok=True)
    (series_dir / "config").mkdir(exist_ok=True)

    print(f"\n✓ Created series: {name}")
    return SeriesConfig(name)


def create_series_child(series: SeriesConfig) -> Optional[SeriesChildConfig]:
    """Create a new child project in a series."""
    print_header(f"NEW PROJECT IN {series.series_name}")

    name = get_input("Project name (use underscores for spaces)")
    if not name:
        print("Project name required.")
        return None

    name = name.replace(" ", "_")

    if (series.projects_dir / name).exists():
        print(f"Project '{name}' already exists in this series.")
        return None

    child = series.create_child_project(name)
    print(f"\n✓ Created project: {name}")
    return child


# ============================================================================
#  PROJECT SELECTION
# ============================================================================

def select_project() -> Optional[object]:
    """Select an existing project or series."""
    print_header("SELECT PROJECT")

    all_projects = list_all_projects()
    singles = all_projects["single"]
    series_list = all_projects["series"]

    if not singles and not series_list:
        print("No projects found. Create a new project first.")
        input("\nPress Enter to continue...")
        return None

    # Build options list
    options = []
    project_map = {}

    if singles:
        print("\n  SINGLE PROJECTS:")
        for p in singles:
            options.append(f"[Single] {p}")
            project_map[len(options)] = ("single", p)

    if series_list:
        print("\n  SERIES:")
        for s in series_list:
            options.append(f"[Series] {s}")
            project_map[len(options)] = ("series", s)

    choice = print_menu(options, "Select a project:")

    if choice == 0:
        return None

    proj_type, name = project_map[choice]

    if proj_type == "single":
        return ProjectConfig(name)
    else:
        # For series, ask which child project
        series = SeriesConfig(name)
        children = series.list_child_projects()

        if not children:
            print(f"\nNo projects in series '{name}'. Create one?")
            if confirm("Create new project"):
                return create_series_child(series)
            return series

        print_header(f"SERIES: {name}")
        child_options = children + ["[Create New Project]"]
        child_choice = print_menu(child_options, "Select a project:")

        if child_choice == 0:
            return None
        elif child_choice == len(child_options):
            return create_series_child(series)
        else:
            return series.get_child_project(children[child_choice - 1])


# ============================================================================
#  SCRIPT EDITOR
# ============================================================================

def create_pitch_template(project_name: str) -> str:
    """Create a default pitch template."""
    return f"""# {project_name} - Pitch


**Edit this file to develop your story pitch**
"""


def edit_pitch(config) -> bool:
    """Open pitch input for a project."""
    print_header("GIVE PITCH")

    pitch_path = config.script_dir / "pitch.md"

    # Create pitch file if it doesn't exist
    if not pitch_path.exists():
        print("No pitch file found. Creating new pitch template...")
        pitch_path.parent.mkdir(parents=True, exist_ok=True)
        pitch_path.write_text(create_pitch_template(config.project_name), encoding="utf-8")
        print("✓ Created pitch.md with template\n")

    # Show current pitch
    print("Current pitch:\n")
    print("-" * 40)
    content = pitch_path.read_text(encoding="utf-8")
    # Show first 20 lines
    lines = content.split("\n")
    for line in lines[:20]:
        print(line)
    if len(lines) > 20:
        print(f"... ({len(lines) - 20} more lines)")
    print("-" * 40)

    print("\nOptions:")
    print("  [1] Edit pitch (opens in editor)")
    print("  [2] Enter new pitch here")
    print("  [3] View full pitch")
    print("  [0] Back")

    choice = input("\nChoice: ").strip()

    if choice == "1":
        # Open in default editor
        if os.name == 'nt':
            os.system(f'notepad "{pitch_path}"')
        else:
            editor = os.environ.get('EDITOR', 'nano')
            os.system(f'{editor} "{pitch_path}"')
        return True

    elif choice == "2":
        print("\nEnter your pitch (type 'END' on a new line when done):\n")
        lines = []
        while True:
            line = input()
            if line.strip() == "END":
                break
            lines.append(line)

        if lines:
            pitch_path.parent.mkdir(parents=True, exist_ok=True)
            pitch_path.write_text("\n".join(lines), encoding="utf-8")
            print("\n✓ Pitch saved!")
            return True

    elif choice == "3":
        if pitch_path.exists():
            print("\n" + pitch_path.read_text(encoding="utf-8"))
            input("\nPress Enter to continue...")

    return False


def run_prometheus_writer(config):
    """Run full Prometheus Writer pipeline: pitch → story → beats → shots → prompts."""
    print_header("PROMETHEUS WRITER PIPELINE")

    pitch_path = config.script_dir / "pitch.md"
    if not pitch_path.exists():
        print("No pitch file found. Creating new pitch template...")
        pitch_path.parent.mkdir(parents=True, exist_ok=True)
        pitch_path.write_text(create_pitch_template(config.project_name), encoding="utf-8")
        print("✓ Created pitch.md with template")
        print("\nPlease edit the pitch file before running Prometheus Writer.")
        input("\nPress Enter to continue...")
        return

    print("Prometheus Writer Pipeline (4 steps):")
    print("\n  Step 1: pitch.md → STORY_DOCUMENT.md [PROMETHEUS]")
    print("          Quality gates, iteration, dynamic task planning")
    print("          Develops characters, environments, sequences")
    print("\n  Step 2: STORY_DOCUMENT.md → Beat_Up.md")
    print("          (Add pacing, B-roll, expressions, frame details)")
    print("\n  Step 3: Beat_Up.md → SHOT_LIST.md")
    print("          (Extract shots + storyboard prompts)")
    print("\n  Step 4: SHOT_LIST.md → Storyboard_Prompts.txt")
    print("          (Configure tags for reference images)")

    print("\nOptions:")
    print("  [1] Run full pipeline (all 4 steps)")
    print("  [2] Run Step 1 only (Prometheus Story)")
    print("  [3] Run Step 2 only (Beats) - requires STORY_DOCUMENT.md")
    print("  [4] Run Step 3 only (Shots) - requires Beat_Up.md")
    print("  [5] Run Step 4 only (Prompts) - requires SHOT_LIST.md")
    print("  [6] Script Ingestion - External script → Prompts")
    print("  [0] Cancel")

    choice = input("\nChoice: ").strip()
    if choice == "0" or choice not in ["1", "2", "3", "4", "5", "6"]:
        return

    # Script Ingestion - redirect to that function
    if choice == "6":
        run_script_ingestion(config)
        return

    # Ask about project size (only for steps that use Prometheus Writer)
    project_size = "unlimited"
    if choice in ["1", "2"]:
        print("\nProject Size (controls word count & shot count):")
        print("  [1] Short (30-60 sec) - ~500 words, 5-10 shots")
        print("  [2] 2-4 Minutes - ~1,500 words, 15-30 shots")
        print("  [3] 10-15 Minutes - ~4,000 words, 40-60 shots")
        print("  [4] 30 Minutes - ~8,000 words, 80-120 shots")
        print("  [5] Unlimited (Novel) - ~40,000 words, 200+ shots")

        size_choice = input("\nChoice [2]: ").strip() or "2"
        size_map = {"1": "short", "2": "2-4min", "3": "10-15min", "4": "30min", "5": "unlimited"}
        project_size = size_map.get(size_choice, "2-4min")

    # Ask about verbose mode (show LLM responses)
    print("\nShow LLM Responses?")
    print("  [1] No - Summary only (default)")
    print("  [2] Yes - Show full LLM responses")

    verbose_choice = input("\nChoice [1]: ").strip() or "1"
    verbose = verbose_choice == "2"

    # LLM Selection for Prometheus Writer
    llm_config = None
    if choice in ["1", "2"]:
        print("\n" + "-" * 40)
        print("  SELECT LLM FOR PROMETHEUS WRITER")
        print("-" * 40)
        llm_config = select_llm()
        if not llm_config:
            print("No LLM selected. Cancelled.")
            input("\nPress Enter to continue...")
            return

    # Import modules
    from prometheus_writer import PrometheusWriter, PROJECT_SIZE_PRESETS
    from beat_writer import BeatWriterV2 as BeatWriter
    from shot_list_generator import run_shot_list_generator as sl_run
    from prompt_configurator import run_prompt_configurator as pc_run

    api_mode = "gemini"  # Default to Gemini 3 Pro for other steps

    if choice in ["1", "2"]:
        size_config = PROJECT_SIZE_PRESETS.get(project_size, PROJECT_SIZE_PRESETS["2-4min"])
        print("\n" + "=" * 60)
        print("  STEP 1: Prometheus Story Development")
        print("=" * 60)
        print(f"  Size: {size_config['name']} (~{size_config['total_words']} words)")
        print(f"  Model: {llm_config.name}")
        print("=" * 60)
        try:
            writer = PrometheusWriter(config, from_script=False, verbose=verbose,
                                      project_size=project_size, llm_config=llm_config)
            writer.run()
            print("✓ Step 1 complete: STORY_DOCUMENT.md")
        except Exception as e:
            print(f"\n⚠ Step 1 failed: {e}")
            input("\nPress Enter to continue...")
            return

    if choice in ["1", "3"]:
        print("\n" + "=" * 60)
        print("  STEP 2: Beat Writer (Concurrent)")
        print("=" * 60)
        try:
            writer = BeatWriter(config.project_dir, concurrent=True, max_workers=4, llm_config=llm_config)
            output = writer.process_all_scenes()
            writer.save_results(output)
            print("✓ Step 2 complete: Beat_Up.md")
        except Exception as e:
            print(f"\n⚠ Step 2 failed: {e}")
            input("\nPress Enter to continue...")
            return

    if choice in ["1", "4"]:
        print("\n" + "=" * 60)
        print("  STEP 3: Shot List Generator")
        print("=" * 60)
        success = sl_run(config, api_mode=api_mode, llm_config=llm_config)
        if not success:
            print("\n⚠ Step 3 failed.")
            input("\nPress Enter to continue...")
            return
        print("✓ Step 3 complete: SHOT_LIST.md")

    if choice in ["1", "5"]:
        print("\n" + "=" * 60)
        print("  STEP 4: Prompt Configurator")
        print("=" * 60)
        success = pc_run(config, api_mode=api_mode, llm_config=llm_config)
        if not success:
            print("\n⚠ Step 4 failed.")
            input("\nPress Enter to continue...")
            return
        print("✓ Step 4 complete: Storyboard_Prompts.txt")

    print("\n" + "=" * 60)
    print("  PIPELINE COMPLETE")
    print("=" * 60)
    input("\nPress Enter to continue...")


def run_beat_writer(config):
    """Run the Beat Writer to expand story into visual beats."""
    print_header("BEAT WRITER")

    story_path = config.script_dir / "STORY_DOCUMENT.md"
    if not story_path.exists():
        print("No STORY_DOCUMENT.md found.")
        print("Run Prometheus Writer first to generate a script from your pitch.")
        input("\nPress Enter to continue...")
        return

    print("Beat Writer will expand STORY_DOCUMENT into Beat_Up.md with:")
    print("  • Visual pacing and timing control")
    print("  • Shot types and camera directions")
    print("  • B-roll opportunities")
    print("  • Dialogue cuts and talk cuts")
    print("  • Frame-by-frame storyboard instructions")

    print("\nAPI Options:")
    print("  [1] Gemini (default)")
    print("  [2] Claude")
    print("  [3] Manual (generates prompts for external use)")
    print("  [0] Cancel")

    choice = input("\nChoice: ").strip()

    api_map = {"1": "gemini", "2": "claude", "3": "manual"}
    if choice not in api_map:
        return

    api_mode = api_map[choice]

    # Import and run
    from beat_writer import BeatWriterV2 as BeatWriter

    print(f"\nStarting Beat Writer with {api_mode} API (Concurrent: 4 workers)...")
    print("=" * 60)

    try:
        writer = BeatWriter(config.project_dir, concurrent=True, max_workers=4)
        output = writer.process_all_scenes()
        writer.save_results(output)
        print("\n✓ Beat_Up.md generated!")
    except Exception as e:
        print(f"\n⚠ Beat Writer encountered an error: {e}")

    input("\nPress Enter to continue...")


def run_prompt_director(config):
    """Run Prometheus Director - per-shot prompt enhancement with quality gates."""
    print_header("PROMETHEUS DIRECTOR")

    prompts_path = config.storyboard_prompts_path
    beat_path = config.script_dir / "Beat_Up.md"

    # Check for input files
    has_prompts = prompts_path.exists()
    has_beats = beat_path.exists()

    if not has_prompts and not has_beats:
        print("No input files found.")
        print("Run Prometheus Writer first to generate prompts.")
        input("\nPress Enter to continue...")
        return

    print("Prometheus Director enhances each shot with 12 visual dimensions:")
    print("")
    print("  SCENE DIMENSIONS:")
    print("    • Composition (8 pts)    • Lighting (8 pts)")
    print("    • Color Palette (8 pts)  • Atmosphere (6 pts)")
    print("    • Environment (8 pts)")
    print("")
    print("  CHARACTER DIMENSIONS:")
    print("    • Emotion (10 pts)       • Expression (8 pts)")
    print("    • Posture (6 pts)        • Position (6 pts)")
    print("    • Action (6 pts)")
    print("")
    print("  META DIMENSIONS:")
    print("    • Technical (6 pts)      • Narrative (6 pts)")
    print("")
    print("  Quality Threshold: 80/100 | Max Iterations: 2 per shot")

    print("\nInput Source:")
    print(f"  [1] Storyboard_Prompts.txt" + (" ✓" if has_prompts else " (not found)"))
    print(f"  [2] Beat_Up.md" + (" ✓" if has_beats else " (not found)"))
    print("  [0] Cancel")

    source_choice = input("\nChoice [1]: ").strip() or "1"

    if source_choice == "0":
        return
    elif source_choice == "2" and not has_beats:
        print("Beat_Up.md not found.")
        input("\nPress Enter to continue...")
        return
    elif source_choice == "1" and not has_prompts:
        print("Storyboard_Prompts.txt not found.")
        input("\nPress Enter to continue...")
        return

    input_source = "prompts" if source_choice == "1" else "beat"

    print("\nProcessing Mode:")
    print("  [1] All shots")
    print("  [2] Single shot")
    print("  [3] Dry run (no API calls)")
    print("  [0] Cancel")

    mode_choice = input("\nChoice [1]: ").strip() or "1"

    if mode_choice == "0":
        return

    target_shot = None
    dry_run = False

    if mode_choice == "2":
        target_shot = input("Enter shot ID (e.g., 1.1 or 1.1a): ").strip()
        if not target_shot:
            print("No shot ID provided.")
            input("\nPress Enter to continue...")
            return
    elif mode_choice == "3":
        dry_run = True

    # Ask about concurrency (only if not targeting a single shot)
    concurrent = 1
    if not target_shot:
        print("\nConcurrency (parallel shots):")
        print("  [1] Sequential (1 at a time) - safest, clearest output")
        print("  [2] 2 parallel - 2x faster")
        print("  [3] 3 parallel - 3x faster")
        print("  [4] 4 parallel - 4x faster (max)")

        concurrency_choice = input("\nChoice [2]: ").strip() or "2"
        concurrent = int(concurrency_choice) if concurrency_choice in ["1", "2", "3", "4"] else 2

    # Ask about verbose mode (show LLM responses)
    print("\nShow LLM Responses?")
    print("  [1] No - Summary only (default)")
    print("  [2] Yes - Show full LLM responses")

    verbose_choice = input("\nChoice [1]: ").strip() or "1"
    verbose = verbose_choice == "2"

    # LLM Selection for Prometheus Director
    print("\n" + "-" * 40)
    print("  SELECT LLM FOR PROMETHEUS DIRECTOR")
    print("-" * 40)
    llm_config = select_llm()
    if not llm_config:
        print("No LLM selected. Cancelled.")
        input("\nPress Enter to continue...")
        return

    # Import and run
    try:
        from prometheus_director import (
            PrometheusDirector, parse_storyboard_prompts, parse_beat_up
        )

        # Load input
        if input_source == "beat":
            with open(beat_path, 'r', encoding='utf-8') as f:
                shots = parse_beat_up(f.read())
        else:
            with open(prompts_path, 'r', encoding='utf-8') as f:
                shots = parse_storyboard_prompts(f.read())

        if not shots:
            print("No shots found in input file.")
            input("\nPress Enter to continue...")
            return

        print(f"\nLoaded {len(shots)} shots from {input_source}")
        print(f"  Model: {llm_config.name}")
        if concurrent > 1:
            print(f"  Processing with {concurrent}x parallelism")
        print("=" * 60)

        # Process
        director = PrometheusDirector(config.project_dir, dry_run=dry_run,
                                       verbose=verbose,
                                       concurrent=concurrent,
                                       llm_config=llm_config)
        director.process_all_shots(shots, target_shot_id=target_shot)

        # Save results
        output_path = config.script_dir / "Enhanced_Prompts.txt"
        director.save_results(output_path)

        print("\n✓ Prometheus Director complete!")
        print(f"  Output: {output_path.name}")

    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()

    input("\nPress Enter to continue...")


def run_script_ingestion(config):
    """Run Script Ingestion - process external script through full pipeline."""
    print_header("SCRIPT INGESTION (Init SI)")

    print("Script Ingestion processes external scripts into storyboard prompts.")
    print("\nThis uses the Prometheus Writer system that:")
    print("  • Dynamically plans tasks based on input complexity")
    print("  • Evaluates each phase output (75+ score to pass)")
    print("  • Automatically revises if quality not met")
    print("  • Develops characters, environments, and sequences")
    print("\nPipeline:")
    print("  Step 1: Prometheus Writer → Step 2: Beat Writer → Step 3: Prompts")

    story_path = config.script_dir / "STORY_DOCUMENT.md"

    print("\nOptions:")
    print("  [1] Paste script content (will save as STORY_DOCUMENT.md)")
    print("  [2] Use existing STORY_DOCUMENT.md" + (" ✓" if story_path.exists() else " (not found)"))
    print("  [0] Cancel")

    choice = input("\nChoice: ").strip()

    if choice == "0":
        return
    elif choice == "1":
        print("\nPaste your script below. When done, type 'END' on a new line and press Enter:")
        lines = []
        while True:
            line = input()
            if line.strip() == "END":
                break
            lines.append(line)

        script_content = "\n".join(lines)
        if not script_content.strip():
            print("No content provided.")
            input("\nPress Enter to continue...")
            return

        # Save as STORY_DOCUMENT.md
        config.script_dir.mkdir(parents=True, exist_ok=True)
        story_path.write_text(script_content, encoding="utf-8")
        print(f"\n✓ Saved script to: {story_path}")

    elif choice == "2":
        if not story_path.exists():
            print("No STORY_DOCUMENT.md found.")
            input("\nPress Enter to continue...")
            return
    else:
        return

    # Ask about project size
    print("\nProject Size (controls word count & shot count):")
    print("  [1] Short (30-60 sec) - ~500 words, 5-10 shots")
    print("  [2] 2-4 Minutes - ~1,500 words, 15-30 shots")
    print("  [3] 10-15 Minutes - ~4,000 words, 40-60 shots")
    print("  [4] 30 Minutes - ~8,000 words, 80-120 shots")
    print("  [5] Unlimited (Novel) - ~40,000 words, 200+ shots")

    size_choice = input("\nChoice [2]: ").strip() or "2"
    size_map = {"1": "short", "2": "2-4min", "3": "10-15min", "4": "30min", "5": "unlimited"}
    project_size = size_map.get(size_choice, "2-4min")

    # LLM Selection for Prometheus Writer
    print("\n" + "-" * 40)
    print("  SELECT LLM FOR PROMETHEUS WRITER")
    print("-" * 40)
    llm_config = select_llm()
    if not llm_config:
        print("No LLM selected. Cancelled.")
        input("\nPress Enter to continue...")
        return

    # Now run Prometheus Writer + Beat Writer + Shot List Generator + Prompt Configurator
    from prometheus_writer import PrometheusWriter, PROJECT_SIZE_PRESETS
    from beat_writer import BeatWriterV2 as BeatWriter
    from shot_list_generator import run_shot_list_generator as sl_run
    from prompt_configurator import run_prompt_configurator as pc_run

    api_mode = "gemini"  # Default to Gemini 3 Pro for other steps
    size_config = PROJECT_SIZE_PRESETS.get(project_size, PROJECT_SIZE_PRESETS["2-4min"])

    print("\n" + "=" * 60)
    print("  STEP 1: Prometheus Writer")
    print("=" * 60)
    print(f"  Size: {size_config['name']} (~{size_config['total_words']} words)")
    print(f"  Model: {llm_config.name}")
    print("=" * 60)
    try:
        writer = PrometheusWriter(config, from_script=True, project_size=project_size, llm_config=llm_config)
        writer.run()
        print("✓ STORY_DOCUMENT.md developed")
    except Exception as e:
        print(f"\n⚠ Prometheus Writer failed: {e}")
        input("\nPress Enter to continue...")
        return

    print("\n" + "=" * 60)
    print("  STEP 2: Beat Writer (Concurrent)")
    print("=" * 60)
    try:
        beat_writer = BeatWriter(config.project_dir, concurrent=True, max_workers=4, llm_config=llm_config)
        output = beat_writer.process_all_scenes()
        beat_writer.save_results(output)
        print("✓ Beat_Up.md generated")
    except Exception as e:
        print(f"\n⚠ Beat Writer failed: {e}")
        input("\nPress Enter to continue...")
        return

    print("\n" + "=" * 60)
    print("  STEP 3: Shot List Generator")
    print("=" * 60)
    success = sl_run(config, api_mode=api_mode, llm_config=llm_config)
    if not success:
        print("\n⚠ Shot List Generator failed.")
        input("\nPress Enter to continue...")
        return
    print("✓ SHOT_LIST.md generated")

    print("\n" + "=" * 60)
    print("  STEP 4: Prompt Configurator")
    print("=" * 60)
    success = pc_run(config, api_mode=api_mode, llm_config=llm_config)
    if not success:
        print("\n⚠ Prompt Configurator failed.")
        input("\nPress Enter to continue...")
        return
    print("✓ Storyboard_Prompts.txt generated")

    print("\n" + "=" * 60)
    print("  INGESTION COMPLETE")
    print("=" * 60)
    input("\nPress Enter to continue...")


# ============================================================================
#  PROJECT MENU
# ============================================================================

def get_project_name(config) -> str:
    """Get the project name from any config type."""
    if hasattr(config, 'project_name'):
        return config.project_name
    elif hasattr(config, 'series_name'):
        return config.series_name
    return "Unknown"


def get_workflow_status(config) -> Dict[str, Tuple[str, str]]:
    """Get status of each workflow step.

    Returns dict of step_name -> (status_text, status_type)
    """
    status = {}

    # Check pitch
    pitch_path = config.script_dir / "pitch.md"
    if pitch_path.exists():
        content = pitch_path.read_text(encoding="utf-8")
        if "[One sentence" in content or len(content) < 200:
            status["pitch"] = ("Template only", "warning")
        else:
            status["pitch"] = ("Ready", "success")
    else:
        status["pitch"] = ("Not created", "info")

    # Check STORY_DOCUMENT
    story_path = config.script_dir / "STORY_DOCUMENT.md"
    if story_path.exists():
        status["story"] = ("Complete", "success")
    else:
        status["story"] = ("Not generated", "info")

    # Check Storyboard_Prompts.txt
    prompts_path = config.storyboard_prompts_path
    if prompts_path.exists():
        status["prompts"] = ("Ready", "success")
    else:
        status["prompts"] = ("Not generated", "info")

    # Check Enhanced_Prompts.txt (Prometheus Director output)
    enhanced_path = config.script_dir / "Enhanced_Prompts.txt"
    if enhanced_path.exists():
        status["enhanced"] = ("Complete", "success")
    else:
        status["enhanced"] = ("Not generated", "info")

    # Check generated images
    images_dir = config.storyboard_images_dir
    if images_dir.exists():
        image_count = len(list(images_dir.glob("*.png"))) + len(list(images_dir.glob("*.jpg")))
        if image_count > 0:
            status["images"] = (f"{image_count} images", "success")
        else:
            status["images"] = ("No images", "info")
    else:
        status["images"] = ("Not started", "info")

    return status


def project_menu(config):
    """Main menu for a selected project.

    PROJECT MENU:
    [1] Give Pitch           Input/edit creative pitch
    [2] Prometheus Writer    Pitch → Story development
    [3] Prometheus Director  Enhance prompts (12 dimensions, quality gates)
    [4] Storyboard Director  Generate images
    [5] View Status          Check project progress
    [6] Extract Characters   Scan prompts for tags & create references
    [7] Story Editor         Edit characters, scenes, or style
    """
    while True:
        name = get_project_name(config)
        print_header(subtitle=f"Project: {name}")

        # Show workflow status summary
        status = get_workflow_status(config)
        print("  ┌─────────────────────────────────────────────────────────────┐")
        print("  │                     WORKFLOW STATUS                          │")
        print("  ├─────────────────────────────────────────────────────────────┤")

        steps = [
            ("1. Pitch", status.get("pitch", ("Unknown", "info"))),
            ("2. Story Document", status.get("story", ("Unknown", "info"))),
            ("3. Storyboard Prompts", status.get("prompts", ("Unknown", "info"))),
            ("4. Enhanced Prompts", status.get("enhanced", ("Unknown", "info"))),
            ("5. Generated Images", status.get("images", ("Unknown", "info"))),
        ]

        for step_name, (step_status, step_type) in steps:
            indicator = {"success": "●", "warning": "◐", "info": "○", "error": "✗"}.get(step_type, "○")
            print(f"  │  {indicator} {step_name:<22} {step_status:<30}│")

        print("  └─────────────────────────────────────────────────────────────┘")

        options = [
            "Give Pitch              Input/edit creative pitch",
            "Prometheus Writer       Pitch → Story development",
            "Prometheus Director     Enhance prompts (12 dimensions, quality gates)",
            "Storyboard Director     Generate images",
            "View Status             Check project progress",
            "Extract Characters      Scan prompts for tags & create references",
            "Story Editor            Edit characters, scenes, or style",
        ]

        choice = print_menu(options, "PROJECT MENU:", back_text="Back to Main Menu")

        if choice == 0:
            break
        elif choice == 1:
            edit_pitch(config)
        elif choice == 2:
            run_prometheus_writer(config)
        elif choice == 3:
            run_prompt_director(config)
        elif choice == 4:
            run_storyboard_director(config)
        elif choice == 5:
            show_project_status(config)
        elif choice == 6:
            run_extract_characters(config)
        elif choice == 7:
            run_story_editor(config)


def run_storyboard_director(config):
    """Run storyboard image generation."""
    print_header("STORYBOARD DIRECTOR")

    # Check for prompts in priority order: Enhanced_Prompts.txt > Storyboard_Prompts.txt
    enhanced_path = config.script_dir / "Enhanced_Prompts.txt"
    prompts_path = config.storyboard_prompts_path

    if enhanced_path.exists():
        active_prompts_path = enhanced_path
        prompts_source = "Enhanced_Prompts.txt (Prometheus Director output)"
    elif prompts_path.exists():
        active_prompts_path = prompts_path
        prompts_source = "Storyboard_Prompts.txt"
    else:
        print("No prompts file found.")
        print("Run Prometheus Writer first to generate prompts.")
        input("\nPress Enter to continue...")
        return

    try:
        from storyboard import parse_storyboard, generate_shot, archive_existing_storyboard
        from character_system import CharacterSystem
        from generate_storyboard import parse_shot_id, shot_in_range

        # Count shots from the active prompts file
        shots = parse_storyboard(active_prompts_path)
        print(f"Using: {prompts_source}")
        print(f"Found {len(shots)} shots to generate.")

        # Generator selection - Seedream 4.5 is default
        print("\nImage Generator:")
        print("  [1] Seedream 4.5 (Replicate) - default")
        print("  [2] Nano Banana Pro (Gemini)")

        gen_choice = input("\nChoice [1]: ").strip() or "1"
        generator = "nano_banana" if gen_choice == "2" else "seedream"

        # Ask for range
        print("\nGenerate range:")
        print("  [1] All shots")
        print("  [2] Specific range")
        print("  [0] Cancel")

        range_choice = input("\nChoice [1]: ").strip() or "1"

        if range_choice == "0":
            return

        start_shot = None
        end_shot = None

        if range_choice == "2":
            start_shot = input("Start shot (e.g., 1.1): ").strip() or None
            end_shot = input("End shot (e.g., 5.5): ").strip() or None

        # Filter shots by range
        if start_shot or end_shot:
            start = parse_shot_id(start_shot) if start_shot else (0, 0)
            end = parse_shot_id(end_shot) if end_shot else (999, 999)
            shots = [s for s in shots if shot_in_range(s, start, end)]

        print(f"\nWill generate {len(shots)} shots with {generator}.")
        confirm = input("Proceed? [y/N]: ").strip().lower()
        if confirm not in ('y', 'yes'):
            print("Cancelled.")
            input("\nPress Enter to continue...")
            return

        # Load character manager
        char_manager = CharacterManager(config)
        if char_manager.has_characters():
            char_manager.print_status()

        # Archive existing images
        archive_existing_storyboard(config)
        config.storyboard_images_dir.mkdir(parents=True, exist_ok=True)

        # Generate each shot
        total = len(shots)
        for idx, shot in enumerate(shots, 1):
            print(f"\n[GEN] Processing SHOT {shot.id} ({idx}/{total})")
            try:
                saved_paths = generate_shot(
                    shot, config, char_manager,
                    api_key=config.get_api_key(),
                    generator=generator,
                    use_character_selection=True
                )
                for path in saved_paths:
                    print(f"[GEN] Saved: {path.name}")
            except Exception as e:
                print(f"[ERROR] Failed: {e}")

        print("\n✓ Storyboard generation complete!")

    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()

    input("\nPress Enter to continue...")


def run_extract_characters(config):
    """Extract characters and environments from prompts."""
    print_header("EXTRACT CHARACTERS")

    prompts_path = config.storyboard_prompts_path
    if not prompts_path.exists():
        print("No Storyboard_Prompts.txt found.")
        print("Run Prometheus Writer first to generate prompts.")
        input("\nPress Enter to continue...")
        return

    print("This will scan Storyboard_Prompts.txt for [TAG] markers and:")
    print("  1. Create folders for each character and environment tag")
    print("  2. Populate empty folders with storyboard images (fallback)")
    print("  3. Scan folders for user-provided reference images")
    print("  4. Use Gemini to analyze prompts + images for visual descriptions")
    print("  5. Generate multi-angle shots using Nano Banana:")
    print("     - Characters: 16:9 multi-angle shots (head/body rotations)")
    print("     - Environments: 16:9 multi-angle location shots")
    print("  6. Run character labeler to update character_config.json")
    print("")
    print("TIP: Add your own reference images to character/environment folders")
    print("     BEFORE running this to use them as input for generation.")

    print("\nOptions:")
    print("  [1] Extract & Label Only (no image generation)")
    print("  [2] Extract, Generate Sheets & Label (uses Nano Banana API)")
    print("  [0] Cancel")

    choice = input("\nChoice [1]: ").strip() or "1"

    if choice == "0":
        return

    generate_sheets = choice == "2"

    try:
        from extract_characters import extract_characters
        extract_characters(config, generate_sheets=generate_sheets)
        safe_print("\n✓ Character extraction complete!")
        if generate_sheets:
            safe_print("  Reference sheets are now available for storyboard generation.")
    except Exception as e:
        safe_print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()

    input("\nPress Enter to continue...")


def run_story_editor(config):
    """Run the Story Editor to modify characters, scenes, or style."""
    print_header("STORY EDITOR")

    print("  Edit your project's story, characters, scenes, or visual style.")
    print("  Changes will update relevant documents and optionally regenerate frames.\n")

    # Scope selection
    print("  Edit Scope:")
    print("  [1] All (analyze all documents)")
    print("  [2] Character (appearance, personality, arc)")
    print("  [3] Scene (locations, atmosphere, environment)")
    print("  [4] Style (visual style, color, lighting)")
    print("  [0] Cancel")

    scope_choice = input("\nChoice [1]: ").strip() or "1"

    if scope_choice == "0":
        return

    scope_map = {"1": "all", "2": "character", "3": "scene", "4": "style"}
    scope = scope_map.get(scope_choice, "all")

    # Get change request
    scope_hints = {
        "character": "(e.g., 'Make Mei older', 'Give the villain a scar')",
        "scene": "(e.g., 'Change to night setting', 'Add rain to outdoor scenes')",
        "style": "(e.g., 'Make it more noir', 'Use warmer colors')",
        "all": "(e.g., 'Make the protagonist older', 'Change the setting to night')"
    }

    print(f"\n  Describe the change you want to make:")
    print(f"  {scope_hints.get(scope, '')}")
    print()
    change_request = input("  > ").strip()

    if not change_request:
        print("\n  [CANCELLED] No change specified")
        input("\nPress Enter to continue...")
        return

    # Ask about frame regeneration
    print("\n  Regenerate affected frames?")
    print("  [1] Yes - Update documents and regenerate frames (default)")
    print("  [2] No - Only update documents")

    regen_choice = input("\nChoice [1]: ").strip() or "1"
    regenerate = regen_choice != "2"

    # Run the story editor
    try:
        from story_editor import run_story_edit
        success = run_story_edit(config, change_request, scope=scope, regenerate=regenerate)

        if success:
            print("\n✓ Story edit complete!")
        else:
            print("\n✗ Story edit failed.")
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()

    input("\nPress Enter to continue...")


def show_project_status(config):
    """Show detailed project status."""
    name = get_project_name(config)
    print_header(subtitle=f"Project Status: {name}")

    # Project info
    print("  ┌─────────────────────────────────────────────────────────────┐")
    print("  │                     PROJECT INFORMATION                      │")
    print("  ├─────────────────────────────────────────────────────────────┤")
    print(f"  │  Name: {name:<53}│")
    print(f"  │  Path: {str(config.project_dir)[:53]:<53}│")
    print("  └─────────────────────────────────────────────────────────────┘")

    # Asset counts
    print("\n  ┌─────────────────────────────────────────────────────────────┐")
    print("  │                        ASSETS                                │")
    print("  ├─────────────────────────────────────────────────────────────┤")

    char_count = len(config.list_characters()) if hasattr(config, 'list_characters') else 0
    env_count = len(config.list_environments()) if hasattr(config, 'list_environments') else 0
    prop_count = len(config.list_props()) if hasattr(config, 'list_props') else 0

    print(f"  │  Characters:    {char_count:<44}│")
    print(f"  │  Environments:  {env_count:<44}│")
    print(f"  │  Props:         {prop_count:<44}│")
    print("  └─────────────────────────────────────────────────────────────┘")

    # Script files
    print("\n  ┌─────────────────────────────────────────────────────────────┐")
    print("  │                     SCRIPT FILES                             │")
    print("  ├─────────────────────────────────────────────────────────────┤")

    files = [
        ("pitch.md", config.script_dir / "pitch.md"),
        ("STORY_DOCUMENT.md", config.script_dir / "STORY_DOCUMENT.md"),
        ("Beat_Up.md", config.script_dir / "Beat_Up.md"),
        ("Storyboard_Prompts.txt", config.storyboard_prompts_path),
        ("Enhanced_Prompts.txt", config.script_dir / "Enhanced_Prompts.txt"),
    ]

    # Determine which prompts file will be used for storyboard generation
    enhanced_path = config.script_dir / "Enhanced_Prompts.txt"
    active_prompts = "Enhanced_Prompts.txt" if enhanced_path.exists() else "Storyboard_Prompts.txt"

    for name, path in files:
        if path.exists():
            size = path.stat().st_size
            size_str = f"{size:,} bytes" if size < 1024 else f"{size/1024:.1f} KB"
            # Mark the active prompts file
            if name == active_prompts:
                print(f"  │  ★ {name:<25} {size_str:<20} [ACTIVE]│")
            else:
                print(f"  │  ● {name:<25} {size_str:<25}│")
        else:
            print(f"  │  ○ {name:<25} {'Not created':<25}│")

    print("  └─────────────────────────────────────────────────────────────┘")

    # Generated images
    print("\n  ┌─────────────────────────────────────────────────────────────┐")
    print("  │                   GENERATED IMAGES                           │")
    print("  ├─────────────────────────────────────────────────────────────┤")

    images_dir = config.storyboard_images_dir
    if images_dir.exists():
        png_count = len(list(images_dir.glob("*.png")))
        jpg_count = len(list(images_dir.glob("*.jpg")))
        total = png_count + jpg_count
        print(f"  │  Total Images:  {total:<44}│")
        print(f"  │  Location:      {str(images_dir.name):<44}│")
    else:
        print(f"  │  No images generated yet                                   │")

    print("  └─────────────────────────────────────────────────────────────┘")

    input("\n  Press Enter to continue...")


# ============================================================================
#  MAIN ENTRY POINT
# ============================================================================

def main():
    """Main entry point for Prometheus UI.

    Implements the main menu from LEAD_DESIGNER_INSTRUCTION.md Section 7.2:
    [1] New Project          Create project with folder structure
    [2] Open Project         Select existing project
    """
    while True:
        print_header()

        # Show main menu box
        print("  ┌─────────────────────────────────────────────────────────────┐")
        print("  │                    PROJECT MANAGEMENT UI                     │")
        print("  ├─────────────────────────────────────────────────────────────┤")
        print("  │                                                              │")
        print("  │  Cinematic Prompt Sequence Generator for AI Image Generation│")
        print("  │                                                              │")
        print("  │  Two Core Systems:                                           │")
        print("  │  • Prometheus Writer: Pitch → Story (Logos/Ethos/Pathos)    │")
        print("  │  • Prometheus Director: Story → Visual Production Package   │")
        print("  │                                                              │")
        print("  │  Features:                                                   │")
        print("  │  • Visual Beat Expansion with Pacing Control                │")
        print("  │  • AI-Powered Character Selection per Shot                  │")
        print("  │  • Multi-Generator Support (Seedream 4.5 / Nano Banana)     │")
        print("  │                                                              │")
        print("  └─────────────────────────────────────────────────────────────┘")

        options = [
            "New Project             Create project with folder structure",
            "Open Project            Select existing project",
        ]

        choice = print_menu(options, "MAIN MENU:", back_text="Exit")

        if choice == 0:
            print("\n  Goodbye!\n")
            break

        elif choice == 1:
            # New project
            print_header(subtitle="New Project")
            type_options = [
                "Single Project          Standalone project",
                "Series                  Multiple related projects with shared assets"
            ]
            type_choice = print_menu(type_options, "Select project type:")

            if type_choice == 1:
                config = create_single_project()
                if config:
                    project_menu(config)
            elif type_choice == 2:
                series = create_series()
                if series:
                    # Ask to create first child project
                    if confirm("Create first project in series"):
                        child = create_series_child(series)
                        if child:
                            project_menu(child)

        elif choice == 2:
            # Open existing
            config = select_project()
            if config:
                project_menu(config)


if __name__ == "__main__":
    main()

