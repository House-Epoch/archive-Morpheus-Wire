"""Compatibility wrapper for :mod:`pipeline.graph.validators.continuity`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph.validators import continuity as _continuity

if __name__ == "__main__":
    _continuity.main()
else:
    sys.modules[__name__] = _continuity
