"""Compatibility wrapper for :mod:`pipeline.graph.scene_map.pack_builder`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph.scene_map import pack_builder as _pack_builder

sys.modules[__name__] = _pack_builder
