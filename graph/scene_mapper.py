"""Compatibility wrapper for :mod:`pipeline.graph.scene_map.mapper`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph.scene_map import mapper as _mapper

sys.modules[__name__] = _mapper
