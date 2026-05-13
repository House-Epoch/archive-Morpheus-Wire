"""Compatibility wrapper for :mod:`pipeline.graph.prompt_assembler.refiner`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph.prompt_assembler import refiner as _refiner

sys.modules[__name__] = _refiner
