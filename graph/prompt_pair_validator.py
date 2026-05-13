"""Compatibility wrapper for :mod:`pipeline.graph.validators.prompt_pair`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.graph.validators import prompt_pair as _prompt_pair

if __name__ == "__main__":
    _prompt_pair.main()
else:
    sys.modules[__name__] = _prompt_pair
