"""Compatibility wrapper for :mod:`pipeline.graph.prompt_assembler`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph import prompt_assembler as _prompt_assembler

sys.modules[__name__] = _prompt_assembler
