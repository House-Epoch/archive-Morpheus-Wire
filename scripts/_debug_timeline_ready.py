#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import shutil
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from web.workspace_graph_v5 import project_graph_v5_for_workspace
from web.workspace_media import _resolve_frame_image_display_rel, _resolve_frame_image_rel
from web.workspace_timeline import _build_timeline_frames, _materialized_manifest_frames

SB = os.environ["MORPHEUSWIRE_SUPABASE_URL"].rstrip("/")
KEY = os.environ["MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY"]
PID = "this_is_a_cult_test_1784803194618_01ky78yxqs3jbvr7s49qds7hve"
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}


def main() -> None:
    enc = urllib.parse.quote(PID)
    req = urllib.request.Request(
        f"{SB}/rest/v1/screenwire_project_assets?project_id=eq.{enc}"
        "&logical_path=eq.graph%2Fnarrative_graph.v5.json"
        "&select=storage_bucket,storage_object_path,updated_at",
        headers=H,
    )
    with urllib.request.urlopen(req) as resp:
        row = json.loads(resp.read().decode())[0]
    print("graph updated", row["updated_at"])
    req = urllib.request.Request(
        f"{SB}/storage/v1/object/sign/{row['storage_bucket']}/{row['storage_object_path']}",
        data=json.dumps({"expiresIn": 120}).encode(),
        headers={**H, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        sign = json.loads(resp.read().decode())
    url = sign["signedURL"] if sign["signedURL"].startswith("http") else f"{SB}/storage/v1{sign['signedURL']}"
    with urllib.request.urlopen(url) as resp:
        graph = json.loads(resp.read().decode())
    frame0 = graph["frames"][0]
    print(
        "raw image_artifact_id=",
        frame0.get("image_artifact_id"),
        "storage_object_path=",
        frame0.get("storage_object_path"),
    )
    projected = project_graph_v5_for_workspace(graph, {})
    fid = frame0["frame_id"]
    pf = projected["frames"][fid]
    print(
        "projected composed=",
        pf.get("composed_image_path"),
        "storage=",
        pf.get("storage_object_path"),
    )
    mats = _materialized_manifest_frames({}, projected)
    m0 = next(item for item in mats if item["frameId"] == fid)
    print(
        "materialized gen=",
        m0.get("generatedImagePath"),
        "storage=",
        m0.get("storage_object_path"),
    )
    td = Path(tempfile.mkdtemp())
    try:
        ready = _resolve_frame_image_rel(
            td,
            fid,
            m0.get("generatedImagePath"),
            storage_object_path=m0.get("storage_object_path"),
        )
        disp = _resolve_frame_image_display_rel(
            td,
            fid,
            m0.get("generatedImagePath"),
            storage_object_path=m0.get("storage_object_path"),
        )
        print("resolve ready=", ready, "disp=", disp)
        (td / "graph").mkdir()
        (td / "graph" / "narrative_graph.v5.json").write_text(
            json.dumps(graph), encoding="utf-8"
        )
        (td / "graph" / "narrative_graph.json").write_text(
            json.dumps(projected), encoding="utf-8"
        )
        tl = _build_timeline_frames(td, {})
        t0 = next(item for item in tl if item["id"] == fid)
        ready_n = sum(1 for item in tl if item["status"] == "complete" and item.get("imageUrl"))
        print("timeline status=", t0["status"], "img=", t0["imageUrl"])
        print("ready_count=", ready_n, "/", len(tl))
    finally:
        shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    main()
