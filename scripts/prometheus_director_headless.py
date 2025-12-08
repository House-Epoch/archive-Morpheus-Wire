"""Headless Prometheus Director - Non-interactive wrapper for GUI integration.

This module provides programmatic access to the Prometheus Director
without any input() calls or terminal-specific output.

Usage:
    from prometheus_director_headless import run_director, DirectorConfig
    
    config = DirectorConfig(
        project_config=my_project_config,
        input_source="prompts",  # or "beat"
        llm_config=my_llm_config,
        concurrent=2,
        verbose=False
    )
    
    result = run_director(config, progress_callback=my_callback)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol
import sys

# Add scripts directory to path for imports
scripts_dir = Path(__file__).parent
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

from project_config import ProjectConfig
from llm_selector import LLMConfig


class InputSource(Enum):
    """Input source for the Director."""
    PROMPTS = "prompts"  # Storyboard_Prompts.txt
    BEAT = "beat"        # Beat_Up.md


class ProgressCallback(Protocol):
    """Protocol for progress reporting."""
    def on_start(self, operation: str, total_steps: int) -> None: ...
    def on_progress(self, step: int, message: str) -> None: ...
    def on_complete(self, operation: str, success: bool, message: str = "") -> None: ...
    def on_log(self, message: str, level: str = "info") -> None: ...


class NullProgressCallback:
    """No-op progress callback for when none is provided."""
    def on_start(self, operation: str, total_steps: int) -> None: pass
    def on_progress(self, step: int, message: str) -> None: pass
    def on_complete(self, operation: str, success: bool, message: str = "") -> None: pass
    def on_log(self, message: str, level: str = "info") -> None: pass


@dataclass
class DirectorConfig:
    """Configuration for the Director."""
    project_config: ProjectConfig
    input_source: str = "prompts"  # "prompts" or "beat"
    llm_config: Optional[LLMConfig] = None
    concurrent: int = 2  # Number of parallel shots
    verbose: bool = False
    dry_run: bool = False
    target_shot: Optional[str] = None  # Single shot ID to process


@dataclass
class DirectorResult:
    """Result from the Director."""
    success: bool
    shots_processed: int = 0
    shots_total: int = 0
    output_path: Optional[Path] = None
    error_message: str = ""
    shot_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)


class CancelledException(Exception):
    """Raised when operation is cancelled."""
    pass


def run_director(
    config: DirectorConfig,
    progress_callback: Optional[ProgressCallback] = None,
    cancellation_check: Optional[Callable[[], bool]] = None
) -> DirectorResult:
    """Run the Prometheus Director.
    
    Args:
        config: Director configuration
        progress_callback: Optional callback for progress updates
        cancellation_check: Optional function that returns True if cancelled
    
    Returns:
        DirectorResult with success status and outputs
    """
    cb = progress_callback or NullProgressCallback()
    check_cancelled = cancellation_check or (lambda: False)
    
    result = DirectorResult(success=False)
    pc = config.project_config
    
    try:
        from prometheus_director import (
            PrometheusDirector, parse_storyboard_prompts, parse_beat_up
        )
        
        # Determine input file
        if config.input_source == "beat":
            input_path = pc.script_dir / "Beat_Up.md"
            parse_fn = parse_beat_up
        else:
            input_path = pc.storyboard_prompts_path
            parse_fn = parse_storyboard_prompts
        
        if not input_path.exists():
            raise ValueError(f"Input file not found: {input_path.name}")
        
        # Load shots
        cb.on_log(f"Loading shots from {input_path.name}")
        with open(input_path, 'r', encoding='utf-8') as f:
            shots = parse_fn(f.read())
        
        if not shots:
            raise ValueError("No shots found in input file")
        
        result.shots_total = len(shots)
        cb.on_log(f"Loaded {len(shots)} shots")
        cb.on_start("Prometheus Director", len(shots))
        
        if check_cancelled():
            raise CancelledException("Operation cancelled")
        
        # Create director
        director = PrometheusDirector(
            pc.project_dir,
            dry_run=config.dry_run,
            verbose=config.verbose,
            concurrent=config.concurrent,
            llm_config=config.llm_config
        )
        
        # Process shots
        cb.on_log(f"Processing with {config.concurrent}x parallelism")
        director.process_all_shots(shots, target_shot_id=config.target_shot)
        
        # Save results
        output_path = pc.script_dir / "Enhanced_Prompts.txt"
        director.save_results(output_path)
        
        result.success = True
        result.shots_processed = len(shots)
        result.output_path = output_path
        cb.on_complete("Prometheus Director", True,
                      f"Enhanced {len(shots)} shots → {output_path.name}")

    except CancelledException as e:
        result.error_message = str(e)
        cb.on_complete("Prometheus Director", False, "Cancelled by user")

    except Exception as e:
        result.error_message = str(e)
        cb.on_log(f"Error: {e}", "error")
        cb.on_complete("Prometheus Director", False, str(e))

    return result


def get_input_source_info(project_config: ProjectConfig) -> Dict[str, Dict[str, Any]]:
    """Get info about available input sources.

    Returns:
        Dict with info about each input source
    """
    prompts_path = project_config.storyboard_prompts_path
    beat_path = project_config.script_dir / "Beat_Up.md"

    return {
        "prompts": {
            "name": "Storyboard_Prompts.txt",
            "exists": prompts_path.exists(),
            "path": prompts_path
        },
        "beat": {
            "name": "Beat_Up.md",
            "exists": beat_path.exists(),
            "path": beat_path
        }
    }


def count_shots(project_config: ProjectConfig, input_source: str = "prompts") -> int:
    """Count shots in an input file without fully parsing.

    Args:
        project_config: Project configuration
        input_source: "prompts" or "beat"

    Returns:
        Number of shots found, or 0 if file doesn't exist
    """
    from prometheus_director import parse_storyboard_prompts, parse_beat_up

    if input_source == "beat":
        input_path = project_config.script_dir / "Beat_Up.md"
        parse_fn = parse_beat_up
    else:
        input_path = project_config.storyboard_prompts_path
        parse_fn = parse_storyboard_prompts

    if not input_path.exists():
        return 0

    try:
        with open(input_path, 'r', encoding='utf-8') as f:
            shots = parse_fn(f.read())
        return len(shots)
    except Exception:
        return 0

