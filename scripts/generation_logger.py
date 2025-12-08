#!/usr/bin/env python3
"""Generation Logger - Detailed logging for storyboard generation pipeline.

Provides structured, visual logging for tracking data flow through the generation process.

Usage:
    from generation_logger import GenerationLogger
    
    log = GenerationLogger()
    log.start_shot("1.1", "Marcus enters office")
    log.log_characters(["marcus", "anything_katy"])
    log.log_references([{"name": "marcus_ref.png", "size": "2560x1440", "aspect": "16:9"}])
    log.log_prompt(enhanced_prompt)
    log.log_api_call("Seedream 4.5", {"prompt": "...", "images": 3})
    log.log_result("success", "shot_1_1_marcus_enters.png")
    log.end_shot()
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


class GenerationLogger:
    """Structured logger for storyboard generation pipeline."""
    
    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self.current_shot = None
        self.step_count = 0
        self.start_time = None
        
    def _print(self, msg: str):
        """Print if verbose mode is enabled."""
        if self.verbose:
            print(msg)
    
    def _timestamp(self) -> str:
        """Get current timestamp."""
        return datetime.now().strftime("%H:%M:%S")
    
    def _elapsed(self) -> str:
        """Get elapsed time since start."""
        if self.start_time:
            elapsed = (datetime.now() - self.start_time).total_seconds()
            return f"{elapsed:.1f}s"
        return "0.0s"
    
    # ═══════════════════════════════════════════════════════════════════════
    #  SHOT LIFECYCLE
    # ═══════════════════════════════════════════════════════════════════════
    
    def start_shot(self, shot_id: str, title: str, aspect_ratio: str = "16:9"):
        """Log start of shot generation."""
        self.current_shot = shot_id
        self.step_count = 0
        self.start_time = datetime.now()
        
        self._print(f"\n{'═' * 80}")
        self._print(f"  SHOT {shot_id}: {title}")
        self._print(f"  Target Aspect Ratio: {aspect_ratio}")
        self._print(f"  Started: {self._timestamp()}")
        self._print(f"{'═' * 80}")
    
    def end_shot(self, success: bool = True, output_path: str = None):
        """Log end of shot generation."""
        status = "✓ SUCCESS" if success else "✗ FAILED"
        self._print(f"\n{'─' * 80}")
        self._print(f"  [{status}] SHOT {self.current_shot} completed in {self._elapsed()}")
        if output_path:
            self._print(f"  Output: {output_path}")
        self._print(f"{'═' * 80}\n")
        self.current_shot = None
    
    def step(self, name: str):
        """Log a processing step."""
        self.step_count += 1
        self._print(f"\n[STEP {self.step_count}] {name}")
        self._print(f"{'─' * 40}")
    
    # ═══════════════════════════════════════════════════════════════════════
    #  CHARACTER & REFERENCE LOGGING
    # ═══════════════════════════════════════════════════════════════════════
    
    def log_character_selection(self, detected: List[str], selected: List[str] = None):
        """Log character detection and selection."""
        self.step("Character Selection")
        self._print(f"  Detected in prompt: {detected if detected else '(none)'}")
        if selected is not None:
            self._print(f"  Selected by AI: {selected if selected else '(none)'}")
    
    def log_reference_loading(self, char_id: str, path: str, 
                               original_size: str = None, 
                               target_aspect: str = None,
                               resized: bool = False):
        """Log reference image loading."""
        self._print(f"  [{char_id.upper()}]")
        self._print(f"    Source: {path}")
        if original_size:
            self._print(f"    Original: {original_size}")
        if target_aspect and resized:
            self._print(f"    Resized to: {target_aspect} (letterboxed)")
        elif target_aspect:
            self._print(f"    Aspect: {target_aspect}")
    
    def log_references_summary(self, count: int, total_size_kb: float = None):
        """Log summary of loaded references."""
        self._print(f"\n  Total references: {count}")
        if total_size_kb:
            self._print(f"  Total size: {total_size_kb:.1f} KB")
    
    # ═══════════════════════════════════════════════════════════════════════
    #  PROMPT LOGGING  
    # ═══════════════════════════════════════════════════════════════════════
    
    def log_prompt_context(self, style_guide: bool, characters: List[str]):
        """Log what's being added to prompt context."""
        self.step("Building Prompt")
        self._print(f"  Style guide included: {style_guide}")
        self._print(f"  Character context: {characters if characters else '(none)'}")
    
    def log_prompt_full(self, prompt: str, max_lines: int = 30):
        """Log the full enhanced prompt."""
        self._print(f"\n  {'─' * 60}")
        self._print(f"  ENHANCED PROMPT:")
        self._print(f"  {'─' * 60}")
        lines = prompt.split('\n')
        for i, line in enumerate(lines[:max_lines]):
            if line.strip():
                self._print(f"  {line}")
        if len(lines) > max_lines:
            self._print(f"  ... ({len(lines) - max_lines} more lines)")
        self._print(f"  {'─' * 60}")
    
    def log_prompt_stats(self, char_count: int, word_count: int):
        """Log prompt statistics."""
        self._print(f"\n  Prompt stats: {word_count} words, {char_count} chars")

    # ═══════════════════════════════════════════════════════════════════════
    #  API CALL LOGGING
    # ═══════════════════════════════════════════════════════════════════════

    def log_api_request(self, generator: str, aspect_ratio: str,
                        ref_count: int, has_aspect_template: bool = False):
        """Log API request details."""
        self.step(f"API Request: {generator}")
        self._print(f"  Generator: {generator}")
        self._print(f"  Output aspect: {aspect_ratio}")
        self._print(f"  Reference images: {ref_count}")
        if has_aspect_template:
            self._print(f"  Aspect template: prepended (match_input_image mode)")

    def log_api_images(self, images: List[Dict]):
        """Log details of images being sent to API."""
        self._print(f"\n  Images in request:")
        for i, img in enumerate(images, 1):
            name = img.get("name", f"image_{i}")
            size = img.get("size", "unknown")
            img_type = img.get("type", "reference")
            self._print(f"    [{i}] {name} ({size}) - {img_type}")

    def log_api_response(self, success: bool, duration_sec: float,
                         output_size: str = None, error: str = None):
        """Log API response."""
        if success:
            self._print(f"\n  ✓ Response received in {duration_sec:.1f}s")
            if output_size:
                self._print(f"  Output size: {output_size}")
        else:
            self._print(f"\n  ✗ Request failed after {duration_sec:.1f}s")
            if error:
                self._print(f"  Error: {error}")

    # ═══════════════════════════════════════════════════════════════════════
    #  OUTPUT LOGGING
    # ═══════════════════════════════════════════════════════════════════════

    def log_save(self, path: str, size_kb: float = None):
        """Log file save."""
        self._print(f"\n  Saved: {path}")
        if size_kb:
            self._print(f"  Size: {size_kb:.1f} KB")

    def log_archive(self, items: List[str], archive_path: str):
        """Log archiving of previous assets."""
        self._print(f"\n  [ARCHIVE] Moving {len(items)} item(s) to {archive_path}")
        for item in items:
            self._print(f"    - {item}")

    # ═══════════════════════════════════════════════════════════════════════
    #  BATCH/PIPELINE LOGGING
    # ═══════════════════════════════════════════════════════════════════════

    def start_pipeline(self, project_name: str, total_shots: int,
                       generator: str, start_shot: str = None, end_shot: str = None):
        """Log start of generation pipeline."""
        self._print(f"\n{'╔' + '═' * 78 + '╗'}")
        self._print(f"{'║'} STORYBOARD GENERATION PIPELINE{' ' * 47}{'║'}")
        self._print(f"{'╠' + '═' * 78 + '╣'}")
        self._print(f"{'║'} Project: {project_name:<68}{'║'}")
        self._print(f"{'║'} Generator: {generator:<66}{'║'}")
        self._print(f"{'║'} Total shots: {total_shots:<64}{'║'}")
        if start_shot or end_shot:
            range_str = f"{start_shot or 'start'} → {end_shot or 'end'}"
            self._print(f"{'║'} Range: {range_str:<70}{'║'}")
        self._print(f"{'║'} Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S'):<68}{'║'}")
        self._print(f"{'╚' + '═' * 78 + '╝'}\n")

    def end_pipeline(self, success_count: int, fail_count: int,
                     total_duration_sec: float):
        """Log end of generation pipeline."""
        total = success_count + fail_count
        mins = int(total_duration_sec // 60)
        secs = total_duration_sec % 60

        self._print(f"\n{'╔' + '═' * 78 + '╗'}")
        self._print(f"{'║'} PIPELINE COMPLETE{' ' * 60}{'║'}")
        self._print(f"{'╠' + '═' * 78 + '╣'}")
        self._print(f"{'║'} Successful: {success_count}/{total}{' ' * (65 - len(str(success_count)) - len(str(total)))}{'║'}")
        self._print(f"{'║'} Failed: {fail_count}/{total}{' ' * (69 - len(str(fail_count)) - len(str(total)))}{'║'}")
        self._print(f"{'║'} Duration: {mins}m {secs:.1f}s{' ' * (66 - len(str(mins)) - len(f'{secs:.1f}'))}{'║'}")
        self._print(f"{'╚' + '═' * 78 + '╝'}\n")

    def log_shot_progress(self, current: int, total: int, shot_id: str):
        """Log shot progress in batch."""
        pct = (current / total) * 100
        bar_len = 30
        filled = int(bar_len * current / total)
        bar = '█' * filled + '░' * (bar_len - filled)
        self._print(f"\n[{bar}] {current}/{total} ({pct:.0f}%) - Shot {shot_id}")

    # ═══════════════════════════════════════════════════════════════════════
    #  PHASE LOGGING (for agentic editor)
    # ═══════════════════════════════════════════════════════════════════════

    def start_phase(self, phase_num: int, phase_name: str):
        """Log start of a phase."""
        self._print(f"\n{'▓' * 80}")
        self._print(f"  PHASE {phase_num}: {phase_name}")
        self._print(f"{'▓' * 80}")

    def end_phase(self, phase_num: int, results: Dict = None):
        """Log end of a phase."""
        self._print(f"\n{'░' * 80}")
        self._print(f"  PHASE {phase_num} COMPLETE")
        if results:
            for key, value in results.items():
                self._print(f"    {key}: {value}")
        self._print(f"{'░' * 80}")

    # ═══════════════════════════════════════════════════════════════════════
    #  DATA INSPECTION
    # ═══════════════════════════════════════════════════════════════════════

    def log_data(self, label: str, data: Any, max_str_len: int = 200):
        """Log arbitrary data with formatting."""
        self._print(f"\n  {label}:")
        if isinstance(data, dict):
            for k, v in data.items():
                v_str = str(v)
                if len(v_str) > max_str_len:
                    v_str = v_str[:max_str_len] + "..."
                self._print(f"    {k}: {v_str}")
        elif isinstance(data, list):
            for i, item in enumerate(data[:10]):
                item_str = str(item)
                if len(item_str) > max_str_len:
                    item_str = item_str[:max_str_len] + "..."
                self._print(f"    [{i}] {item_str}")
            if len(data) > 10:
                self._print(f"    ... ({len(data) - 10} more items)")
        else:
            data_str = str(data)
            if len(data_str) > max_str_len:
                data_str = data_str[:max_str_len] + "..."
            self._print(f"    {data_str}")

    def log_json(self, label: str, data: Any, indent: int = 2):
        """Log data as formatted JSON."""
        self._print(f"\n  {label}:")
        try:
            formatted = json.dumps(data, indent=indent, default=str)
            for line in formatted.split('\n')[:20]:
                self._print(f"    {line}")
        except Exception:
            self._print(f"    {data}")


# Global logger instance
_logger: Optional[GenerationLogger] = None


def get_logger(verbose: bool = True) -> GenerationLogger:
    """Get or create the global logger instance."""
    global _logger
    if _logger is None:
        _logger = GenerationLogger(verbose=verbose)
    return _logger


def set_logger(logger: GenerationLogger):
    """Set a custom logger instance."""
    global _logger
    _logger = logger

