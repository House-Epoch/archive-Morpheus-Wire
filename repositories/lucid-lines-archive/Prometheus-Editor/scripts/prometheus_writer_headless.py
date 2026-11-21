"""Headless Prometheus Writer - Non-interactive wrapper for GUI integration.

This module provides programmatic access to the Prometheus Writer pipeline
without any input() calls or terminal-specific output.

Usage:
    from prometheus_writer_headless import run_writer_pipeline, WriterConfig

    config = WriterConfig(
        project_config=my_project_config,
        steps=[1, 2, 3, 4],  # Which steps to run
        project_size="2-4min",
        llm_config=my_llm_config,
        verbose=False
    )

    result = run_writer_pipeline(config, progress_callback=my_callback)
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from io import StringIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol
import sys
import threading

# Add scripts directory to path for imports
scripts_dir = Path(__file__).parent
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

from project_config import ProjectConfig
from llm_selector import LLMConfig


class WriterStep(Enum):
    """Steps in the Prometheus Writer pipeline."""
    PROMETHEUS_STORY = 1  # pitch.md → STORY_DOCUMENT.md
    BEAT_WRITER = 2       # STORY_DOCUMENT.md → Beat_Up.md
    SHOT_LIST = 3         # Beat_Up.md → SHOT_LIST.md
    PROMPT_CONFIG = 4     # SHOT_LIST.md → Storyboard_Prompts.txt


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


class CallbackWriter:
    """A file-like object that redirects writes to a callback."""

    def __init__(self, callback: Callable[[str], None], original_stdout):
        self.callback = callback
        self.original_stdout = original_stdout
        self.buffer = ""
        self._in_callback = False  # Prevent recursion

    def write(self, text: str) -> int:
        """Write text, sending complete lines to callback."""
        if not text:
            return 0

        # If we're already in a callback, write to original stdout to prevent recursion
        if self._in_callback:
            return self.original_stdout.write(text)

        self.buffer += text

        # Process complete lines
        while '\n' in self.buffer:
            line, self.buffer = self.buffer.split('\n', 1)
            if line.strip():  # Only send non-empty lines
                self._in_callback = True
                try:
                    self.callback(line)
                finally:
                    self._in_callback = False

        return len(text)

    def flush(self) -> None:
        """Flush any remaining buffer content."""
        if self.buffer.strip() and not self._in_callback:
            self._in_callback = True
            try:
                self.callback(self.buffer)
            finally:
                self._in_callback = False
            self.buffer = ""
        if hasattr(self.original_stdout, 'flush'):
            self.original_stdout.flush()


@contextmanager
def redirect_stdout_to_callback(callback: Callable[[str], None]):
    """Context manager to redirect stdout to a callback function."""
    original_stdout = sys.stdout
    writer = CallbackWriter(callback, original_stdout)
    sys.stdout = writer
    try:
        yield
    finally:
        writer.flush()
        sys.stdout = original_stdout


@dataclass
class WriterConfig:
    """Configuration for the Writer pipeline."""
    project_config: ProjectConfig
    steps: List[int] = field(default_factory=lambda: [1, 2, 3, 4])
    project_size: str = "2-4min"  # short, 2-4min, 10-15min, 30min, unlimited
    llm_config: Optional[LLMConfig] = None
    verbose: bool = False
    beat_writer_workers: int = 4
    api_mode: str = "gemini"  # For steps 3 and 4


@dataclass
class WriterResult:
    """Result from the Writer pipeline."""
    success: bool
    completed_steps: List[int]
    failed_step: Optional[int] = None
    error_message: str = ""
    outputs: Dict[int, Path] = field(default_factory=dict)


def create_pitch_template(project_name: str) -> str:
    """Create a pitch template for a new project."""
    return f"""# {project_name} - Pitch

## Logline
[One sentence summary of your story]

## Synopsis
[2-3 paragraph overview of the story]

## Characters
- **[Character Name]**: [Brief description]

## Setting
[Time period, location, world details]

## Tone
[Comedy, drama, action, etc.]

## Target Audience
[Who is this for?]
"""


def run_writer_pipeline(
    config: WriterConfig,
    progress_callback: Optional[ProgressCallback] = None,
    cancellation_check: Optional[Callable[[], bool]] = None
) -> WriterResult:
    """Run the Prometheus Writer pipeline.
    
    Args:
        config: Pipeline configuration
        progress_callback: Optional callback for progress updates
        cancellation_check: Optional function that returns True if cancelled
    
    Returns:
        WriterResult with success status and outputs
    """
    cb = progress_callback or NullProgressCallback()
    check_cancelled = cancellation_check or (lambda: False)
    
    result = WriterResult(success=False, completed_steps=[])
    steps_to_run = sorted(config.steps)
    total_steps = len(steps_to_run)
    
    cb.on_start("Prometheus Writer Pipeline", total_steps)
    
    # Import modules
    from prometheus_writer import PrometheusWriter, PROJECT_SIZE_PRESETS
    from beat_writer import BeatWriterV2 as BeatWriter
    from shot_list_generator import run_shot_list_generator as sl_run
    from prompt_configurator import run_prompt_configurator as pc_run
    
    pc = config.project_config
    current_step_idx = 0

    # Redirect stdout to callback for verbose output
    def log_line(line: str):
        cb.on_log(line, "info")

    with redirect_stdout_to_callback(log_line):
        try:
            # Step 1: Prometheus Story
            if 1 in steps_to_run:
                if check_cancelled():
                    raise CancelledException("Pipeline cancelled")

                current_step_idx += 1
                cb.on_progress(current_step_idx, "Step 1: Prometheus Story Development")

                pitch_path = pc.script_dir / "pitch.md"
                if not pitch_path.exists():
                    pitch_path.parent.mkdir(parents=True, exist_ok=True)
                    pitch_path.write_text(create_pitch_template(pc.project_name), encoding="utf-8")
                    cb.on_log("Created pitch.md template", "warning")
                    raise ValueError("Pitch file created. Please edit before running.")

                cb.on_log(f"Using project size: {config.project_size}")
                writer = PrometheusWriter(
                    pc, from_script=False, verbose=config.verbose,
                    project_size=config.project_size, llm_config=config.llm_config
                )
                writer.run()

                result.completed_steps.append(1)
                result.outputs[1] = pc.script_dir / "STORY_DOCUMENT.md"
                cb.on_log("Step 1 complete: STORY_DOCUMENT.md", "success")

            # Step 2: Beat Writer
            if 2 in steps_to_run:
                if check_cancelled():
                    raise CancelledException("Pipeline cancelled")

                current_step_idx += 1
                cb.on_progress(current_step_idx, "Step 2: Beat Writer (Concurrent)")

                story_path = pc.script_dir / "STORY_DOCUMENT.md"
                if not story_path.exists():
                    raise ValueError("STORY_DOCUMENT.md not found. Run Step 1 first.")

                writer = BeatWriter(pc.project_dir, concurrent=True,
                                   max_workers=config.beat_writer_workers,
                                   llm_config=config.llm_config)
                output = writer.process_all_scenes()
                writer.save_results(output)

                result.completed_steps.append(2)
                result.outputs[2] = pc.script_dir / "Beat_Up.md"
                cb.on_log("Step 2 complete: Beat_Up.md", "success")

            # Step 3: Shot List Generator
            if 3 in steps_to_run:
                if check_cancelled():
                    raise CancelledException("Pipeline cancelled")

                current_step_idx += 1
                cb.on_progress(current_step_idx, "Step 3: Shot List Generator")

                beat_path = pc.script_dir / "Beat_Up.md"
                if not beat_path.exists():
                    raise ValueError("Beat_Up.md not found. Run Step 2 first.")

                success = sl_run(pc, api_mode=config.api_mode, llm_config=config.llm_config)
                if not success:
                    raise RuntimeError("Shot List Generator failed")

                result.completed_steps.append(3)
                result.outputs[3] = pc.script_dir / "SHOT_LIST.md"
                cb.on_log("Step 3 complete: SHOT_LIST.md", "success")

            # Step 4: Prompt Configurator
            if 4 in steps_to_run:
                if check_cancelled():
                    raise CancelledException("Pipeline cancelled")

                current_step_idx += 1
                cb.on_progress(current_step_idx, "Step 4: Prompt Configurator")

                shot_list_path = pc.script_dir / "SHOT_LIST.md"
                if not shot_list_path.exists():
                    raise ValueError("SHOT_LIST.md not found. Run Step 3 first.")

                success = pc_run(pc, api_mode=config.api_mode, llm_config=config.llm_config)
                if not success:
                    raise RuntimeError("Prompt Configurator failed")

                result.completed_steps.append(4)
                result.outputs[4] = pc.storyboard_prompts_path
                cb.on_log("Step 4 complete: Storyboard_Prompts.txt", "success")

            # All done
            result.success = True
            cb.on_complete("Prometheus Writer Pipeline", True,
                          f"Completed {len(result.completed_steps)} steps")

        except CancelledException as e:
            result.error_message = str(e)
            cb.on_complete("Prometheus Writer Pipeline", False, "Cancelled by user")

        except Exception as e:
            result.failed_step = steps_to_run[current_step_idx - 1] if current_step_idx > 0 else None
            result.error_message = str(e)
            cb.on_log(f"Error: {e}", "error")
            cb.on_complete("Prometheus Writer Pipeline", False, str(e))

    return result


class CancelledException(Exception):
    """Raised when pipeline is cancelled."""
    pass


def get_project_size_options() -> Dict[str, Dict[str, Any]]:
    """Get available project size presets for UI dropdowns.

    Returns:
        Dict mapping size key to display info
    """
    from prometheus_writer import PROJECT_SIZE_PRESETS

    return {
        key: {
            "name": preset["name"],
            "words": preset["total_words"],
            "shots": f"{preset.get('min_shots', '?')}-{preset.get('max_shots', '?')}"
        }
        for key, preset in PROJECT_SIZE_PRESETS.items()
    }

