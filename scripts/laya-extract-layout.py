#!/usr/bin/env python3
"""Explicit PDF-geometry recognition for experimental Story Atom ingest.

Requires: pip install pymupdf
Use only on screenplays whose geometry you have independently verified.
Speaker/dialogue lanes are SOURCE EVIDENCE, not canonical story entities.
"""
import argparse
import bisect
import collections
import hashlib
import json
import re
from pathlib import Path

def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cue-x", type=float, default=266.0)
    parser.add_argument("--dialogue-x", type=float, default=180.0)
    parser.add_argument("--action-x", type=float, default=108.0)
    parser.add_argument("--tolerance", type=float, default=3.0)
    return parser.parse_args()

def main():
    a = parse_args()
    import fitz
    source = a.pdf.resolve()
    if not source.exists():
        raise FileNotFoundError(source)
    doc = fitz.open(str(source))
    lanes = [(a.cue_x, "cue"), (a.dialogue_x, "dialogue"),
             (a.action_x, "action")]
    rows = []
    all_lines = 0
    for page_no, page in enumerate(doc, 1):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                txt = "".join(s["text"] for s in line["spans"]).strip()
                if not txt:
                    continue
                all_lines += 1
                x = line["bbox"][0]
                near = [(abs(x - xx), kind) for xx, kind in lanes
                        if abs(x - xx) <= a.tolerance]
                if not near:
                    continue
                lane = min(near)[1]
                rows.append({"text": txt, "lane": lane,
                             "page": page_no, "x": round(x, 2)})
    if not rows:
        raise ValueError("No rows match the declared PDF layout lanes")
    text = "\n".join(r["text"] for r in rows)
    offset = 0
    for row in rows:
        row["char_start"] = offset
        offset += len(row["text"])
        row["char_end"] = offset
        offset += 1
    starts = [m.start() for m in re.finditer(r"\S+", text)]
    for row in rows:
        row["token_start"] = bisect.bisect_left(starts, row["char_start"])
        row["token_end"] = bisect.bisect_left(starts, row["char_end"])
    cues = []
    pending = None
    orphans, empty_cues, action_rows = [], [], []
    for row in rows:
        if row["lane"] == "cue":
            pending = {"cue": row["text"], "page": row["page"],
                       "cue_token": row["token_start"], "dialogue_rows": []}
            cues.append(pending)
        elif row["lane"] == "dialogue":
            if pending is None:
                orphans.append({"page": row["page"], "text": row["text"]})
            else:
                pending["dialogue_rows"].append(row)
        else:
            pending = None
            action_rows.append({k: row[k] for k in (
                "page", "text", "token_start", "token_end")})
    entries = []
    for c in cues:
        rr = c["dialogue_rows"]
        if not rr:
            empty_cues.append({"cue": c["cue"], "page": c["page"]})
            continue
        entries.append({
            "utterance_id": "source_line_" + str(len(entries)+1),
            "speaker_cue": c["cue"], "cue_page": c["page"],
            "cue_token": c["cue_token"],
            "page_start": rr[0]["page"], "page_end": rr[-1]["page"],
            "token_start": rr[0]["token_start"],
            "token_end": rr[-1]["token_end"],
            "line_rows": len(rr),
            "text": " ".join(r["text"] for r in rr),
        })
    speakers = collections.Counter(e["speaker_cue"] for e in entries)
    result = {
        "file": str(source),
        "file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "page_count": len(doc), "raw_lines": len(rows),
        "all_pdf_text_lines": all_lines, "token_count": len(starts),
        "source_text": text, "entries": entries,
        "action_rows": action_rows, "speakers": speakers.most_common(),
        "orphans": orphans, "empty_cues": empty_cues,
        "parser": {"kind": "pdf_layout_explicit", "cue_x": a.cue_x,
                   "dialogue_x": a.dialogue_x, "action_x": a.action_x,
                   "tolerance": a.tolerance,
                   "unmatched_pdf_lines": all_lines - len(rows)},
        "warning": "Layout-derived candidates only; not Laya discovery or graph canon.",
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
    print(json.dumps({
        "pages": len(doc), "source_tokens": len(starts),
        "layout_rows": len(rows), "lines": len(entries),
        "orphan_rows": len(orphans), "empty_cues": len(empty_cues),
        "output": str(a.output), "file_sha256": result["file_sha256"],
    }))

if __name__ == "__main__":
    main()
