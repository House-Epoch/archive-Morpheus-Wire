from pathlib import Path
import re
root = Path(r"C:\Users\Nikoles\Documents\0.Blackbox\morpheuse-wire\pipeline\spatial")
for path in root.rglob("*.py"):
    text = path.read_text(encoding="utf-8")
    orig = text
    text = text.replace("from directional_engine import", "from pipeline.spatial.native3d import")
    text = text.replace("from directional_engine.", "from pipeline.spatial.native3d.")
    text = text.replace("import directional_engine.", "import pipeline.spatial.native3d.")
    text = text.replace("import directional_engine", "import pipeline.spatial.native3d as directional_engine")
    # mapcog_delivery is excluded — soft-stub import paths stay for optional viewer
    if text != orig:
        path.write_text(text, encoding="utf-8", newline="\n")
        print("fixed", path.relative_to(root.parent.parent.parent))
print("done")
