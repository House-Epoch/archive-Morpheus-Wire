#!/usr/bin/env python3
"""Generate Storyboard Images - Main entry point for storyboard generation.

Project-agnostic version that works with any project in projects/ folder.

CANCELLATION SUPPORT:
- Press Ctrl+C to cancel after current shot completes (graceful)
- Press Ctrl+C twice to force quit immediately
- Create a .cancel file in project folder to signal cancellation
- Use --yes flag to skip confirmation prompt

Usage:
    python generate_storyboard.py <project_name> [--start SHOT] [--end SHOT]
    python generate_storyboard.py Genscape_Journey_of_Creator_and_IP
    python generate_storyboard.py Genscape_Journey_of_Creator_and_IP --start 1.1 --end 5.5
    python generate_storyboard.py Genscape_Journey_of_Creator_and_IP --yes  # Skip confirmation
"""

from __future__ import annotations

import argparse
import shutil
import signal
import sys
import time
import threading
from pathlib import Path
from datetime import datetime
from typing import Optional

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from character_manager import CharacterManager
from storyboard import (
    Shot, parse_storyboard, generate_shot, archive_existing_storyboard
)
from api_monitor import get_monitor, close_all_monitors
from generation_logger import GenerationLogger, get_logger, set_logger
from chunk_validator import validate_storyboard_prompts, StoryboardFormatValidator


# Get the shared API monitor for image generation
IMAGE_MONITOR = get_monitor("gemini-image")


# ============================================================================
#  CANCELLATION SYSTEM
# ============================================================================

class CancellationToken:
    """Thread-safe cancellation token for graceful shutdown.

    Supports:
    - Ctrl+C handling (first = graceful, second = force)
    - File-based cancellation (.cancel file in project folder)
    - Programmatic cancellation via cancel() method
    """

    def __init__(self, project_root: Optional[Path] = None):
        self._cancelled = False
        self._force_quit = False
        self._lock = threading.Lock()
        self._cancel_file = project_root / ".cancel" if project_root else None
        self._ctrl_c_count = 0

        # Clean up any stale cancel file
        if self._cancel_file and self._cancel_file.exists():
            self._cancel_file.unlink()

    @property
    def is_cancelled(self) -> bool:
        """Check if cancellation was requested."""
        with self._lock:
            # Also check for cancel file
            if self._cancel_file and self._cancel_file.exists():
                self._cancelled = True
            return self._cancelled

    @property
    def force_quit(self) -> bool:
        """Check if force quit was requested (double Ctrl+C)."""
        with self._lock:
            return self._force_quit

    def cancel(self, force: bool = False) -> None:
        """Request cancellation."""
        with self._lock:
            self._cancelled = True
            if force:
                self._force_quit = True

    def handle_ctrl_c(self, signum, frame) -> None:
        """Handle Ctrl+C signal."""
        self._ctrl_c_count += 1

        if self._ctrl_c_count == 1:
            print("\n")
            print("=" * 60)
            print("  ⚠ CANCELLATION REQUESTED")
            print("=" * 60)
            print("  Finishing current shot, then stopping...")
            print("  Press Ctrl+C again to force quit immediately")
            print("=" * 60)
            self.cancel(force=False)
        else:
            print("\n[FORCE QUIT] Stopping immediately!")
            self.cancel(force=True)
            sys.exit(1)

    def cleanup(self) -> None:
        """Clean up cancel file if it exists."""
        if self._cancel_file and self._cancel_file.exists():
            try:
                self._cancel_file.unlink()
            except:
                pass


# Global cancellation token
_cancel_token: Optional[CancellationToken] = None


def get_cancel_token() -> Optional[CancellationToken]:
    """Get the global cancellation token."""
    return _cancel_token


def parse_shot_id(shot_id: str) -> tuple:
    """Parse shot ID into (scene, sub, suffix) tuple.

    Handles formats like:
    - "1.1" -> (1, 1, "")
    - "1.1a" -> (1, 1, "a")
    - "2.3b" -> (2, 3, "b")
    """
    import re
    parts = shot_id.split(".")
    scene = int(parts[0])
    if len(parts) > 1:
        # Extract numeric part and optional letter suffix
        match = re.match(r'^(\d+)([a-zA-Z]*)$', parts[1])
        if match:
            sub = int(match.group(1))
            suffix = match.group(2).lower()
        else:
            sub = 1
            suffix = ""
    else:
        sub = 1
        suffix = ""
    return (scene, sub, suffix)


def shot_in_range(shot: Shot, start: tuple, end: tuple) -> bool:
    """Check if shot is within the specified range.

    Compares (scene, sub, suffix) tuples. Suffix comparison uses
    alphabetical order, with empty string coming before any letter.
    """
    shot_tuple = parse_shot_id(shot.id)
    # Compare scene and sub numerically, suffix alphabetically
    return start <= shot_tuple <= end


def refresh_character_config(project: ProjectConfig) -> None:
    """Run character labeler to ensure all input images are processed.

    This updates character_config.json with any new/changed images in:
    - characters/
    - environment/
    - props/
    - style_reference_moodboard/
    - branding/
    """
    print("\n" + "=" * 60)
    print("  REFRESHING CHARACTER CONFIG")
    print("=" * 60)
    print("  Scanning input folders for new/updated images...")

    try:
        from character_labeler import process_project
        process_project(project)
        print("[SUCCESS] Character config updated")
    except Exception as e:
        print(f"[WARN] Could not refresh character config: {e}")
        print("[INFO] Continuing with existing config...")


def confirm_generation(project: ProjectConfig, shots: list, skip_confirm: bool = False) -> bool:
    """Show forecast and ask for confirmation before starting.

    Returns True if user confirms, False to cancel.
    """
    total_shots = len(shots)
    available = IMAGE_MONITOR.tier.rpd - IMAGE_MONITOR.daily.total_requests

    print("\n" + "=" * 60)
    print("  GENERATION PREVIEW")
    print("=" * 60)
    print(f"  Project: {project.project_name}")
    print(f"  Shots to generate: {total_shots}")
    print(f"  API requests needed: ~{total_shots}")
    print(f"  Available today: {available}/{IMAGE_MONITOR.tier.rpd}")
    print("-" * 60)

    if total_shots > available:
        print(f"  [WARNING] May hit daily limit!")
        print(f"     Need {total_shots}, only {available} available")
    else:
        print(f"  [OK] Can complete today")

    print("-" * 60)
    print("  CANCELLATION OPTIONS:")
    print("    • Press Ctrl+C during generation to stop gracefully")
    print("    • Create .cancel file in project folder to stop")
    print("=" * 60)

    if skip_confirm:
        print("\n[INFO] Skipping confirmation (--yes flag)")
        return True

    try:
        response = input("\nProceed with generation? [y/N]: ").strip().lower()
        return response in ('y', 'yes')
    except (KeyboardInterrupt, EOFError):
        print("\n[CANCELLED] Generation cancelled by user")
        return False


def group_shots_by_sequence(shots: list[Shot]) -> dict[int, list[Shot]]:
    """Group shots by sequence number for sequence-level concurrent generation.

    Shots are grouped by their first number (e.g., 1.1, 1.2, 1.3 → sequence 1).
    This allows each sequence to maintain visual consistency while sequences
    can be processed concurrently.

    Args:
        shots: List of Shot objects

    Returns:
        Dictionary mapping sequence number to list of shots in that sequence
    """
    sequences = {}
    for shot in shots:
        # Extract sequence number from shot ID (e.g., "1.1a" → 1)
        try:
            seq_num = int(shot.id.split('.')[0])
            if seq_num not in sequences:
                sequences[seq_num] = []
            sequences[seq_num].append(shot)
        except (ValueError, IndexError):
            # If shot ID doesn't follow pattern, put in sequence 0
            if 0 not in sequences:
                sequences[0] = []
            sequences[0].append(shot)

    return sequences


def run_generation(project: ProjectConfig, start_shot: str = None, end_shot: str = None,
                   archive_existing: bool = True, refresh_config: bool = True,
                   skip_confirm: bool = False, cancel_token: CancellationToken = None,
                   generator: str = "seedream", verbose: bool = False) -> bool:
    """Generate storyboard images for a project.

    Args:
        project: Project configuration
        start_shot: Starting shot ID (e.g., "1.1")
        end_shot: Ending shot ID (e.g., "5.5")
        archive_existing: If True, archive existing storyboard images before generating
        refresh_config: If True, run character labeler to update config before generating
        skip_confirm: If True, skip the confirmation prompt
        cancel_token: Optional cancellation token for graceful shutdown
        generator: Image generator to use - "seedream" (default) or "gemini"
        verbose: If True, enable detailed logging of generation process

    Returns:
        True if completed successfully, False if cancelled or failed
    """
    global _cancel_token

    # Set up cancellation token
    if cancel_token is None:
        cancel_token = CancellationToken(project.project_dir)
    _cancel_token = cancel_token

    # Register Ctrl+C handler
    original_handler = signal.signal(signal.SIGINT, cancel_token.handle_ctrl_c)

    api_key = project.get_api_key()

    if not project.storyboard_prompts_path.is_file():
        raise SystemExit(f"[ERROR] Storyboard not found: {project.storyboard_prompts_path}")

    # Validate and auto-fix storyboard format before parsing
    print("[VALIDATE] Checking storyboard prompt format...")
    validation_result = validate_storyboard_prompts(project.storyboard_prompts_path, auto_fix=True)

    if not validation_result.is_valid:
        print(f"[ERROR] Storyboard format validation failed:")
        for error in validation_result.errors:
            print(f"  - {error}")
        if validation_result.warnings:
            print("[WARNINGS]:")
            for warning in validation_result.warnings:
                print(f"  - {warning}")
        raise SystemExit("[ERROR] Cannot proceed with invalid storyboard format")

    if validation_result.warnings:
        for warning in validation_result.warnings:
            print(f"[INFO] {warning}")

    print(f"[VALIDATE] ✓ Format: {validation_result.format_detected}, {validation_result.shot_count} shots detected")

    shots = parse_storyboard(project.storyboard_prompts_path)
    if not shots:
        raise SystemExit("[ERROR] No shots found after parsing")

    # Filter by range if specified
    if start_shot or end_shot:
        start = parse_shot_id(start_shot) if start_shot else (0, 0)
        end = parse_shot_id(end_shot) if end_shot else (999, 999)
        shots = [s for s in shots if shot_in_range(s, start, end)]

    # Show confirmation prompt
    if not confirm_generation(project, shots, skip_confirm):
        signal.signal(signal.SIGINT, original_handler)
        return False

    # For fresh/full generation: refresh config and archive existing
    is_full_generation = not start_shot and not end_shot

    if is_full_generation:
        # Refresh character config to pick up any new input images
        if refresh_config:
            refresh_character_config(project)

        # Archive existing storyboard images
        if archive_existing:
            archive_existing_storyboard(project)

    # Load character manager (after config refresh)
    char_manager = CharacterManager(project)
    if char_manager.has_characters():
        char_manager.print_status()

    project.storyboard_images_dir.mkdir(parents=True, exist_ok=True)

    total_shots = len(shots)
    completed_shots = 0
    cancelled = False

    # Initialize generation logger for verbose output
    gen_logger = GenerationLogger(verbose=verbose)
    if verbose:
        gen_logger.start_pipeline(project.project_name, total_shots, generator, start_shot, end_shot)

    # Print heads-up forecast
    IMAGE_MONITOR.print_heads_up(total_shots, "shots", avg_requests_per_task=1.0)

    # Group shots by sequence for sequence-level consistency
    sequences = group_shots_by_sequence(shots)
    sequence_order = sorted(sequences.keys())

    print(f"\n[GEN] Processing {len(sequence_order)} sequence(s) with {total_shots} total shots")
    print(f"[GEN] Sequence order: {sequence_order}")
    print(f"[GEN] Each sequence processes linearly to maintain visual consistency\n")

    try:
        # Process sequences sequentially (each sequence maintains its visual identity)
        for seq_num in sequence_order:
            sequence_shots = sequences[seq_num]
            print(f"\n{'='*60}")
            print(f"[GEN] SEQUENCE {seq_num}: {len(sequence_shots)} shots")
            print(f"{'='*60}")

            # Track the lead image for this sequence (first successfully generated shot)
            sequence_lead_image = None

            # Process shots within sequence linearly
            for shot_idx, shot in enumerate(sequence_shots, 1):
                # Check for cancellation BEFORE starting the request
                if cancel_token.is_cancelled:
                    print(f"\n[CANCELLED] Stopping before SHOT {shot.id}")
                    print(f"[CANCELLED] Completed {completed_shots}/{total_shots} shots")
                    cancelled = True
                    break

                idx = completed_shots + shot_idx  # Overall progress counter
                print(f"\n[GEN] Processing SHOT {shot.id} ({idx}/{total_shots})")

                # Log if using sequence lead reference
                if sequence_lead_image:
                    print(f"[GEN] Using sequence lead: {sequence_lead_image.name}")

                if verbose:
                    gen_logger.start_shot(shot.id, shot.title, shot.aspect_ratio)

                start_time = datetime.now()
                success = False
                error_msg = None

                try:
                    if verbose:
                        gen_logger.step("Extracting Tags and References")
                        gen_logger._print(f"  Prompt: {shot.prompt[:100]}...")

                    saved_paths = generate_shot(
                        shot, project, char_manager,
                        api_key=api_key, rate_limiter=None,
                        generator=generator,
                        cancel_event=cancel_token,  # Pass cancellation token
                        sequence_lead_image=sequence_lead_image  # Pass sequence lead for consistency
                    )

                    for path in saved_paths:
                        print(f"[GEN] Saved: {path.name}")
                        if verbose:
                            size_kb = path.stat().st_size / 1024
                            gen_logger._print(f"  ✓ {path.name} ({size_kb:.1f} KB)")

                    success = len(saved_paths) > 0
                    if success:
                        completed_shots += 1
                        # Set the first successful shot as the sequence lead
                        if sequence_lead_image is None and saved_paths:
                            sequence_lead_image = saved_paths[0]
                            print(f"[GEN] Set sequence {seq_num} lead: {sequence_lead_image.name}")
                    print(f"[GEN] ✓ SHOT {shot.id} complete ({idx}/{total_shots})")

                    if verbose:
                        gen_logger.end_shot(success=True, output_path=str(saved_paths[0]) if saved_paths else None)

                except Exception as e:
                    error_msg = str(e)
                    print(f"[ERROR] Failed to generate SHOT {shot.id}: {e}")
                    if verbose:
                        gen_logger.end_shot(success=False)

                finally:
                    response_time = (datetime.now() - start_time).total_seconds()
                    IMAGE_MONITOR.log_request(success=success, response_time=response_time, error=error_msg)

                # Print checkpoint every 10 shots
                if idx % 10 == 0:
                    IMAGE_MONITOR.print_checkpoint(f"After shot {shot.id}")

                # No artificial delay needed - requests are sequential (wait for response before next)

            # Break outer loop if cancelled
            if cancel_token.is_cancelled:
                break

    finally:
        # Restore original signal handler
        signal.signal(signal.SIGINT, original_handler)

        # Clean up cancellation token
        cancel_token.cleanup()

        # Print final summary
        if cancelled:
            print("\n" + "=" * 60)
            print("  GENERATION CANCELLED")
            print("=" * 60)
            print(f"  Completed: {completed_shots}/{total_shots} shots")
            print(f"  Remaining: {total_shots - completed_shots} shots")
            print("  To resume, run with: --start <next_shot_id>")
            print("=" * 60)

        IMAGE_MONITOR.print_summary()

    return not cancelled and completed_shots == total_shots


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate storyboard images",
        epilog="""
CANCELLATION:
  Press Ctrl+C during generation to stop gracefully after current shot.
  Press Ctrl+C twice to force quit immediately.
  Create a .cancel file in the project folder to signal cancellation.
        """
    )
    parser.add_argument("project", help="Project name")
    parser.add_argument("--start", help="Start shot (e.g., 1.1)")
    parser.add_argument("--end", help="End shot (e.g., 5.5)")
    parser.add_argument("--generator", "-g", choices=["seedream", "gemini"],
                        default="seedream",
                        help="Image generator: 'seedream' (default, best consistency) or 'gemini' (Nano Banana Pro)")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Skip confirmation prompt and start immediately")
    parser.add_argument("--no-archive", action="store_true",
                        help="Don't archive existing storyboard images before generating")
    parser.add_argument("--no-refresh", action="store_true",
                        help="Don't refresh character config before generating")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Enable detailed logging of generation process")

    args = parser.parse_args()

    config = ProjectConfig(args.project)
    config.print_status()

    # Run generation
    success = run_generation(
        config,
        start_shot=args.start,
        end_shot=args.end,
        archive_existing=not args.no_archive,
        refresh_config=not args.no_refresh,
        skip_confirm=args.yes,
        generator=args.generator,
        verbose=args.verbose
    )

    if success:
        print("\n✓ Storyboard generation complete!")
    else:
        print("\n✗ Generation was cancelled or failed")
