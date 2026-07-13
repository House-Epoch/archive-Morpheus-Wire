"""Sync streamlined MapCog form/kernel modules into Morpheus Spatial3D.

Copies selected modules from MapCog.ai-prefix-form and rewrites imports to
``pipeline.spatial.worldform`` / ``pipeline.spatial.native3d``.

Does NOT copy mapcog_service, mapcog_delivery, worldagent, worldloom, or
full construct_world city cascade.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SRC = Path(r"C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai-prefix-form")
DST = Path(__file__).resolve().parents[1]
WF = DST / "pipeline" / "spatial" / "worldform"
N3 = DST / "pipeline" / "spatial" / "native3d"

FORM_FILES = [
    "building_pcg.py",
    "unicode_sigils.py",
    "modular_building.py",
    "symbol_index.py",
    "symbol_kinds.py",
    "microform.py",
    "road_parcel.py",
    "terrain.py",
    "__init__.py",
]
WF_TOP = [
    "worldform.py",
    "worldform_catalog.py",
    "form_agent.py",
    "form_emit.py",
    "default_cameras.py",
    "render_policy.py",
]
N3_EXTRA = [
    "geom_prefabs.py",
    "camera_labels.py",
    "interaction.py",
    "vocab.py",
    "world_vocab.py",
]


def rewrite(text: str, kind: str) -> str:
    text = text.replace("from mapcog.form", "from pipeline.spatial.worldform.form")
    text = text.replace("import mapcog.form", "import pipeline.spatial.worldform.form")
    text = text.replace("from mapcog.", "from pipeline.spatial.worldform.")
    text = text.replace("import mapcog.", "import pipeline.spatial.worldform.")
    text = text.replace("from directional_engine.", "from pipeline.spatial.native3d.")
    text = text.replace("import directional_engine.", "import pipeline.spatial.native3d.")
    if kind == "form":
        text = re.sub(
            r"from pipeline\.spatial\.worldform\.form\.([a-zA-Z0-9_]+) import",
            r"from .\1 import",
            text,
        )
    if kind == "worldform_top":
        text = re.sub(
            r"from pipeline\.spatial\.worldform\.form import",
            "from .form import",
            text,
        )
        text = re.sub(
            r"from pipeline\.spatial\.worldform\.([a-zA-Z0-9_]+) import",
            r"from .\1 import",
            text,
        )
    return text


def copy_one(src: Path, dst: Path, kind: str) -> bool:
    if not src.is_file():
        print(f"MISSING {src}", file=sys.stderr)
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(rewrite(src.read_text(encoding="utf-8"), kind), encoding="utf-8", newline="\n")
    print(f"  {dst.relative_to(DST)}")
    return True


def main() -> int:
    if not SRC.is_dir():
        print(f"MapCog source not found: {SRC}", file=sys.stderr)
        return 2
    n = 0
    print("=== form ===")
    for name in FORM_FILES:
        if copy_one(SRC / "mapcog" / "form" / name, WF / "form" / name, "form"):
            n += 1
    print("=== worldform top ===")
    for name in WF_TOP:
        if copy_one(SRC / "mapcog" / name, WF / name, "worldform_top"):
            n += 1
    print("=== native3d extras ===")
    for name in N3_EXTRA:
        if copy_one(SRC / "directional_engine" / name, N3 / name, "native3d"):
            n += 1
    print(f"copied {n} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
