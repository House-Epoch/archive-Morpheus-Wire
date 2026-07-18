#!/usr/bin/env python3
"""Convenience entrypoint for ``python -m pipeline.testbed``."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from pipeline.testbed.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
