"""Unified Verbose Logging for Prometheus Director.

Provides consistent emoji-based verbose output across all components.
Replaces scattered verbose patterns like:
    if self.verbose: print(f"📋 Planning goal: {goal}")

With centralized logging:
    self.logger.log('planning', f"Planning goal: {goal}")
"""

from datetime import datetime
from typing import Optional

# Import Unicode utilities for safe console output
try:
    from unicode_utils import safe_print
except ImportError:
    # Fallback if unicode_utils not available
    safe_print = print


class VerboseLogger:
    """Unified verbose logging with emoji-based output."""
    
    # Emoji mapping for different log levels
    EMOJIS = {
        'planning': '📋',
        'execution': '▶️',
        'initialization': '🚀',
        'success': '✅',
        'error': '❌',
        'thinking': '🧠',
        'context': '📚',
        'task': '✓',
        'warning': '⚠️',
        'info': 'ℹ️',
        'debug': '🔍',
        'api': '🌐',
        'cache': '💾',
        'reasoning': '🧩',
        'quality': '⭐',
        'progress': '⏳',
    }
    
    def __init__(self, component: str, verbose: bool = False):
        """Initialize logger for a component.
        
        Args:
            component: Name of the component (e.g., 'AgenticAgent', 'BeatWriter')
            verbose: Whether to enable verbose output
        """
        self.component = component
        self.verbose = verbose
        self.step_count = 0
    
    def log(self, level: str, message: str, **kwargs) -> None:
        """Log a message with emoji prefix.

        Args:
            level: Log level (planning, execution, success, error, etc.)
            message: Message to log
            **kwargs: Additional context (not used in basic version)
        """
        if not self.verbose:
            return

        emoji = self.EMOJIS.get(level, '•')
        timestamp = datetime.now().strftime("%H:%M:%S")
        safe_print(f"[{timestamp}] {emoji} [{self.component}] {message}")
    
    def step(self, name: str) -> None:
        """Log a numbered step.

        Args:
            name: Step name/description
        """
        if not self.verbose:
            return

        self.step_count += 1
        safe_print(f"\n📍 [STEP {self.step_count}] {name}")

    def section(self, title: str) -> None:
        """Log a section header.

        Args:
            title: Section title
        """
        if not self.verbose:
            return

        safe_print(f"\n{'='*60}")
        safe_print(f"  {title}")
        safe_print(f"{'='*60}")

    def subsection(self, title: str) -> None:
        """Log a subsection header.

        Args:
            title: Subsection title
        """
        if not self.verbose:
            return

        safe_print(f"\n{'-'*60}")
        safe_print(f"  {title}")
        safe_print(f"{'-'*60}")
    
    def success(self, message: str) -> None:
        """Log a success message."""
        self.log('success', message)
    
    def error(self, message: str) -> None:
        """Log an error message."""
        self.log('error', message)
    
    def warning(self, message: str) -> None:
        """Log a warning message."""
        self.log('warning', message)
    
    def info(self, message: str) -> None:
        """Log an info message."""
        self.log('info', message)
    
    def debug(self, message: str) -> None:
        """Log a debug message."""
        self.log('debug', message)
    
    def api_call(self, endpoint: str, method: str = "POST") -> None:
        """Log an API call."""
        self.log('api', f"{method} {endpoint}")
    
    def cache_hit(self, key: str) -> None:
        """Log a cache hit."""
        self.log('cache', f"Cache hit: {key}")
    
    def cache_miss(self, key: str) -> None:
        """Log a cache miss."""
        self.log('cache', f"Cache miss: {key}")
    
    def reasoning_step(self, phase: str, detail: str) -> None:
        """Log a reasoning step.
        
        Args:
            phase: Reasoning phase (Perception, Analysis, Planning, etc.)
            detail: Phase details
        """
        self.log('reasoning', f"{phase}: {detail}")
    
    def quality_score(self, score: float, threshold: float, passed: bool) -> None:
        """Log a quality score.
        
        Args:
            score: Quality score
            threshold: Quality threshold
            passed: Whether score passed threshold
        """
        status = "✓ PASS" if passed else "✗ FAIL"
        self.log('quality', f"{status} - Score: {score:.1f}/{threshold:.1f}")
    
    def progress(self, current: int, total: int, message: str = "") -> None:
        """Log progress.
        
        Args:
            current: Current item number
            total: Total items
            message: Optional message
        """
        percent = (current / total * 100) if total > 0 else 0
        msg = f"Progress: {current}/{total} ({percent:.0f}%)"
        if message:
            msg += f" - {message}"
        self.log('progress', msg)

