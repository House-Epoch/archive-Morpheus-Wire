"""Terminal-only graph-v5 pipeline testbed and evidence reporting."""

from pipeline.testbed.cli import main, run_testbed
from pipeline.testbed.progress import TerminalProgress

__all__ = ["TerminalProgress", "main", "run_testbed"]
