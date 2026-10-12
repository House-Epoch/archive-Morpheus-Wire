"""One-off evaluation of bluedoor-align-test live run against alignment goals."""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "sandboxes" / "bluedoor-align-test" / "store.db"
ART = Path(__file__).resolve().parents[1] / "sandboxes" / "bluedoor-align-test" / "agents"


def main() -> None:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row

    print("=== NODE COUNTS ===")
    for row in con.execute(
        "SELECT type, COUNT(*) AS n FROM nodes WHERE is_current=1 "
        "GROUP BY type ORDER BY n DESC"
    ):
        print(f"{row['n']:4d}  {row['type']}")

    print("\n=== CHRONO lines ===")
    for row in con.execute(
        "SELECT cid, fields FROM nodes WHERE is_current=1 AND type='chr' ORDER BY cid"
    ):
        f = json.loads(row["fields"] or "{}")
        print(row["cid"], "|", (f.get("line") or "")[:110])
        if f.get("sweep_close"):
            print("   sweep_close:", str(f["sweep_close"])[:220])
        if f.get("grain_check"):
            print("   grain_check:", str(f["grain_check"])[:120])

    print("\n=== SCENES ===")
    for row in con.execute(
        "SELECT cid, fields FROM nodes WHERE is_current=1 AND type='scene' ORDER BY cid"
    ):
        f = json.loads(row["fields"] or "{}")
        dlg = f.get("dialogue") or []
        print(
            row["cid"],
            "|",
            f.get("title"),
            "| dialogue ids:",
            len(dlg),
            dlg[:6],
        )

    print("\n=== BEATS weight ===")
    beats = list(
        con.execute(
            "SELECT cid, fields FROM nodes WHERE is_current=1 AND type='beat' ORDER BY cid"
        )
    )
    evts = con.execute(
        "SELECT COUNT(*) FROM nodes WHERE is_current=1 AND type='evt'"
    ).fetchone()[0]
    print(f"{len(beats)} beats, {evts} peer evt nodes")
    sizes = []
    for row in beats:
        f = json.loads(row["fields"] or "{}")
        n_evt = len(f.get("events") or [])
        sizes.append(n_evt)
        print(
            row["cid"],
            f"evt={n_evt}",
            f"turn={f.get('turn')}",
            "|",
            (f.get("intent") or "")[:90],
        )
    if sizes:
        print(f"evt-per-beat min={min(sizes)} max={max(sizes)} mean={sum(sizes)/len(sizes):.1f}")

    print("\n=== FRAMES emphasis ===")
    frames = list(
        con.execute(
            "SELECT cid, fields FROM nodes WHERE is_current=1 AND type='frame' ORDER BY cid"
        )
    )
    by_evt: dict[str, list] = defaultdict(list)
    for row in frames:
        f = json.loads(row["fields"] or "{}")
        by_evt[str(f.get("evt_id"))].append((row["cid"], f))
    multi = {k: v for k, v in by_evt.items() if len(v) > 1 and k != "None"}
    print(
        f"{len(frames)} frames over {len(by_evt)} evt keys; multi-frame events: {len(multi)}"
    )
    for k, v in list(multi.items())[:4]:
        print(f"  {k} -> {len(v)} frames")
        for cid, f in sorted(v, key=lambda x: x[1].get("delivery_order") or 0):
            print(
                "   ",
                cid,
                f.get("shot"),
                f.get("motion_phase"),
                (f.get("composition") or "")[:100],
            )

    print("\n=== FRAME fields patched? ===")
    pos = light = sound = state = 0
    for row in frames:
        f = json.loads(row["fields"] or "{}")
        pos += bool(f.get("position") or f.get("bearing"))
        light += bool(f.get("light") or f.get("weather"))
        sound += bool(f.get("sound"))
        state += bool(f.get("state") or f.get("subject_states"))
    print(f"position/bearing={pos} light/weather={light} sound={sound} state={state} / {len(frames)}")
    patch_n = con.execute("SELECT COUNT(*) FROM patches").fetchone()[0]
    print("patches table rows:", patch_n)

    print("\n=== DIALOGUE ===")
    print("dlg", con.execute("SELECT COUNT(*) FROM nodes WHERE is_current=1 AND type='dlg'").fetchone()[0])
    print("dlgx", con.execute("SELECT COUNT(*) FROM nodes WHERE is_current=1 AND type='dlgx'").fetchone()[0])

    # Nested evt check: any beat fields containing objects instead of ids?
    nested = 0
    for row in beats:
        f = json.loads(row["fields"] or "{}")
        for e in f.get("events") or []:
            if isinstance(e, dict):
                nested += 1
    print("\n=== PEER NODE LAW ===")
    print("nested event objects inside beats:", nested)

    # Chrono cap-hunt signal
    print("\n=== CHRONO CAP-HUNT SIGNALS ===")
    for row in con.execute(
        "SELECT cid, fields FROM nodes WHERE is_current=1 AND type='chr'"
    ):
        f = json.loads(row["fields"] or "{}")
        sc = str(f.get("sweep_close") or "")
        if any(x in sc.lower() for x in ("24-70", "24–70", "band", "cap", "scene")):
            print(row["cid"], "suspicious sweep_close:", sc[:200])
    print("(end cap-hunt scan)")

    # Sample role prefixes on disk for policy P2
    print("\n=== PAYLOAD POLICY (chrono prefix) ===")
    prefixes = list(ART.glob("wave_3/chrono_agent/**/prefix.md"))
    if not prefixes:
        prefixes = list(ART.glob("wave_3/chrono_agent/**/*.prefix.md"))
    # walk
    for p in ART.rglob("*chrono*"):
        if p.is_file() and "prefix" in p.name.lower():
            text = p.read_text(encoding="utf-8", errors="replace")
            print(p.relative_to(ART.parent))
            for needle in (
                "for container authors only",
                "chrono_agent has no count ceiling",
                "you have no ceiling",
                "`dlgx_`",
            ):
                print(" ", "HIT" if needle in text else "miss", needle)
            break
    else:
        # list agent dirs
        print("agent dirs sample:", [p.name for p in (ART / "wave_3").iterdir()][:10] if (ART / "wave_3").exists() else "no wave_3")


if __name__ == "__main__":
    main()
