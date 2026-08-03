from __future__ import annotations

import json
import re
from pathlib import Path

from storyatom.config import load_config
from storyatom.ingest.multi import load_grid
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.dialogue import normalize_newlines
from storyatom.v12.findings import ContractError
from storyatom.v12.schema_registry import SchemaRegistry, parse_and_validate_model_wire


def main() -> None:
    cfg = load_config()
    root = Path(cfg.sandbox_root)
    cands = sorted(root.glob("interknotted-ep1-v3*"), key=lambda p: p.stat().st_mtime, reverse=True)
    print("projects", [p.name for p in cands[:5]])
    proj = SandboxProject.open(cfg.sandbox_root, cands[0].name)
    st = proj.read_json("status.json")
    print("project_id", proj.project_id)
    print("status", st.get("status"), st.get("phase"), st.get("error"))
    grid = load_grid(proj)
    source_body = "\n".join(line.text for line in grid.lines)
    print("lines", len(grid.lines), "chars", len(source_body))
    raw_dir = Path(proj.resolve("agents/phase_02_story/raw"))
    files = sorted(raw_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    print("raw", [f.name for f in files])
    reg = SchemaRegistry()
    for f in files[:2]:
        raw = f.read_text(encoding="utf-8")
        try:
            payload = parse_and_validate_model_wire(
                raw, payload_schema="story.schema.json", phase_owner="STORY", registry=reg
            )
            print(f.name, "schema OK")
        except ContractError as exc:
            print(f.name, "schema FAIL", [x.path + " " + x.message for x in exc.findings[:5]])
            d = json.loads(raw)
            payload = d.get("payload") or d
        turns = payload.get("dialogue_turns") or []
        print(f.name, "turns", len(turns))
        bad = 0
        for t in turns:
            text = normalize_newlines(t.get("text") or "")
            if t.get("origin") == "source" and text not in normalize_newlines(source_body):
                bad += 1
                if bad > 8:
                    continue
                print("BAD", t.get("id"), repr(text[:120]))
                words = set(re.findall(r"[a-z0-9']+", text.lower()))
                scored = []
                for line in grid.lines:
                    lw = set(re.findall(r"[a-z0-9']+", line.text.lower()))
                    if not words or not lw:
                        continue
                    sc = len(words & lw) / max(1, len(words))
                    if sc >= 0.35:
                        scored.append((sc, line.line, line.text[:160]))
                scored.sort(reverse=True)
                for row in scored[:3]:
                    print("  src", row)
        print(f.name, "bad_source_exactness_count", bad)


if __name__ == "__main__":
    main()
