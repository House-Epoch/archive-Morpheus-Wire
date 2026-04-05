#!/usr/bin/env python
"""Retry failed frames from batch 1 using seedream model."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

SKILLS_DIR = os.environ.get("SKILLS_DIR", "")
PROJECT_DIR = os.getcwd()
FAILED_FRAMES = ["f_001", "f_004", "f_006", "f_014", "f_022", "f_023", "f_024", "f_025", "f_026"]


def generate_frame_seedream(frame_data):
    skill_path = os.path.join(SKILLS_DIR, "sw_generate_frame_seedream")
    prompt = frame_data["prompt"]
    size = frame_data["size"]
    out_path = frame_data["out_path"]
    ref_images = ",".join(frame_data["ref_images"])
    cmd = [sys.executable, skill_path, "--prompt", prompt, "--size", size, "--out", out_path]
    if ref_images:
        cmd.extend(["--ref-images", ref_images])
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=200, cwd=PROJECT_DIR, encoding="utf-8", errors="replace")
        if result.returncode == 0 and "SUCCESS" in result.stdout:
            return {"status": "success", "frame_id": frame_data["frame_id"], "out": out_path}
        else:
            return {"status": "failed", "frame_id": frame_data["frame_id"], "stdout": result.stdout[:300], "stderr": result.stderr[:300]}
    except Exception as e:
        return {"status": "error", "frame_id": frame_data["frame_id"], "error": str(e)}


def main():
    frames_data = []
    for fid in FAILED_FRAMES:
        path = os.path.join(PROJECT_DIR, "frames", "prompts", f"{fid}_image.json")
        with open(path, encoding="utf-8") as f:
            frames_data.append(json.load(f))

    print(f"Retrying {len(frames_data)} failed frames with seedream...")

    # Run all 9 in parallel
    results = {}
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(generate_frame_seedream, fd): fd["frame_id"] for fd in frames_data}
        for future in as_completed(futures):
            fid = futures[future]
            r = future.result()
            results[fid] = r
            if r["status"] == "success":
                print(f"  OK {fid} -> {r['out']}")
            else:
                print(f"  FAIL {fid}: {r.get('stdout', r.get('error', ''))[:200]}")

    ok = sum(1 for r in results.values() if r["status"] == "success")
    fail = sum(1 for r in results.values() if r["status"] != "success")
    print(f"\nRetry results: {ok} ok, {fail} failed")
    print(json.dumps({fid: r["status"] for fid, r in sorted(results.items())}, indent=2))


if __name__ == "__main__":
    main()
