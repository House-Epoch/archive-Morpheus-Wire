"""Compatibility wrapper for :mod:`pipeline.graph.parser`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph import parser as _parser

sys.modules[__name__] = _parser
