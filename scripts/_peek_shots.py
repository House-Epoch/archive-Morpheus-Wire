import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

# Find sandboxes with many frames under scene_0002, or inspect a given path.
arg = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if arg is None:
    print("=== scan for large scene_0002 frame sets ===")
    for root in sorted(Path("sandboxes").iterdir()):
        db = root / "store.db"
        if not db.is_file():
            continue
        try:
            con = sqlite3.connect(db)
            s2 = con.execute(
                "SELECT COUNT(1) FROM nodes WHERE is_current=1 "
                "AND cid LIKE 'frame_scene_0002_%'"
            ).fetchone()[0]
            total = con.execute(
                "SELECT COUNT(1) FROM nodes WHERE is_current=1 "
                "AND cid LIKE 'frame_%'"
            ).fetchone()[0]
            if s2 >= 10 or total >= 20:
                print(f"{root.name}: scene2={s2} total_frames={total}")
            con.close()
        except Exception as e:
            print(root.name, e)
    raise SystemExit(0)

root = arg
con = sqlite3.connect(root / "store.db")
con.row_factory = sqlite3.Row

print("=== scenes ===")
for row in con.execute(
    "SELECT cid, fields FROM nodes WHERE is_current=1 AND cid LIKE 'scene_%' ORDER BY cid"
):
    f = json.loads(row["fields"])
    print(row["cid"], "title=", f.get("title"), "events=", f.get("events"))

print("\n=== frames under scene_0002 ===")
for row in con.execute(
    "SELECT cid, fields FROM nodes WHERE is_current=1 "
    "AND cid LIKE 'frame_scene_0002_%' ORDER BY cid"
):
    f = json.loads(row["fields"])
    print(
        row["cid"],
        "shot=", f.get("shot"),
        "angle=", f.get("angle"),
        "view=", f.get("view"),
        "place=", f.get("place") or f.get("location"),
        "subjects=", f.get("subjects"),
        "of=", f.get("of"),
        "dialogue=", f.get("dialogue") or f.get("delivers"),
    )
con.close()
