import json
import sqlite3
import sys
from pathlib import Path

name = sys.argv[1] if len(sys.argv) > 1 else "bluedoor-live-validate-1783a6227d"
db = Path("sandboxes") / name / "store.db"
con = sqlite3.connect(db)
print("===", name, "===")

states = con.execute(
    "SELECT cid, fields FROM nodes WHERE is_current=1 AND cid LIKE 'state_%'"
).fetchall()
print("state_ nodes:", len(states))
for cid, f in states[:12]:
    d = json.loads(f)
    print(
        cid,
        "cast=", d.get("cast_id"),
        "name=", d.get("name"),
        "cause=", d.get("cause"),
        "applies=", d.get("applies"),
    )

n_state = 0
sample = None
for cid, f in con.execute(
    "SELECT cid, fields FROM nodes WHERE is_current=1 AND cid LIKE 'frame_%'"
):
    d = json.loads(f)
    if "state" in d:
        n_state += 1
        sample = (cid, d.get("state"))
print("frames with state field:", n_state, "sample:", sample)

print("\ncast state declarations:")
for cid, f in con.execute(
    "SELECT cid, fields FROM nodes WHERE is_current=1 AND cid LIKE 'cast_%'"
):
    d = json.loads(f)
    for k in sorted(d):
        if "state" in k.lower() or "appear" in k.lower() or k in ("states", "ages"):
            val = d[k]
            s = json.dumps(val, ensure_ascii=False)
            print(f"  {cid}.{k}: {s[:300]}")

# states_agent raw
from pathlib import Path as P
raw = list((P("sandboxes") / name / "agents").rglob("states_agent/**/*.json"))
print("\nstates_agent outputs:", raw)
for p in raw:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        nodes = d.get("nodes") or []
        print(p, "nodes", len(nodes), "keys", list(d)[:8])
        for n in nodes[:5]:
            print(" ", n.get("cid"), n.get("name"), n.get("cause"))
    except Exception as e:
        print(p, e)

con.close()
