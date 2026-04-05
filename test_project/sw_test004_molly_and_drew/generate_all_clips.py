#!/usr/bin/env python3
"""Batch video generation with controlled concurrency."""

import json
import glob
import os
import sys
import time
import concurrent.futures
import httpx

PROJECT_DIR = os.getcwd()
ENDPOINT = "http://localhost:8000/internal/generate-video"
MAX_WORKERS = 3  # Controlled concurrency to avoid 502s
MAX_RETRIES = 1

def resolve(p):
    return p if os.path.isabs(p) else os.path.join(PROJECT_DIR, p)

def generate_clip(prompt_data):
    fid = prompt_data["frame_id"]
    seq = prompt_data["sequence_index"]
    dur = prompt_data["duration"]
    prompt_text = prompt_data["prompt"]

    img_path = f"frames/composed/{fid}_gen.png"
    out_path = f"video/clips/{seq:03d}_{fid}.mp4"
    out_abs = resolve(out_path)

    os.makedirs(os.path.dirname(out_abs), exist_ok=True)

    body = {
        "model": "xai/grok-imagine-video",
        "prompt": prompt_text,
        "output_path": out_abs,
        "duration": min(max(dur, 3), 15),
    }

    img_abs = resolve(img_path)
    if os.path.exists(img_abs):
        body["image_path"] = img_abs

    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = httpx.post(ENDPOINT, json=body, timeout=300)
            resp.raise_for_status()
            data = resp.json()

            if os.path.exists(out_abs) and os.path.getsize(out_abs) > 0:
                size_kb = os.path.getsize(out_abs) / 1024
                print(f"OK  {seq:03d} {fid} dur={dur}s size={size_kb:.0f}KB")
                return {"frame_id": fid, "sequence_index": seq, "status": "ok", "path": out_path, "duration": dur}
            else:
                print(f"WARN {seq:03d} {fid} - file missing or empty after generation")
                if attempt < MAX_RETRIES:
                    time.sleep(2)
                    continue
                return {"frame_id": fid, "sequence_index": seq, "status": "failed", "error": "file_missing"}

        except Exception as e:
            print(f"ERR {seq:03d} {fid} attempt={attempt+1}: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(5)
                continue
            return {"frame_id": fid, "sequence_index": seq, "status": "failed", "error": str(e)}

    return {"frame_id": fid, "sequence_index": seq, "status": "failed", "error": "max_retries"}

def main():
    # Load all prompts
    prompts = []
    for f in sorted(glob.glob("video/prompts/f_*_video.json")):
        with open(f) as fh:
            prompts.append(json.load(fh))

    prompts.sort(key=lambda x: x["sequence_index"])
    print(f"Loaded {len(prompts)} prompts")

    # Skip already generated clips
    todo = []
    for p in prompts:
        out_path = resolve(f"video/clips/{p['sequence_index']:03d}_{p['frame_id']}.mp4")
        if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
            print(f"SKIP {p['sequence_index']:03d} {p['frame_id']} - already exists")
        else:
            todo.append(p)

    print(f"\nGenerating {len(todo)} clips with {MAX_WORKERS} workers...\n")

    results = []
    ok_count = 0
    fail_count = 0

    # Process in batches with controlled concurrency
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {executor.submit(generate_clip, p): p for p in todo}
        for future in concurrent.futures.as_completed(future_map):
            result = future.result()
            results.append(result)
            if result["status"] == "ok":
                ok_count += 1
            else:
                fail_count += 1

    # Count skipped as ok
    skipped = len(prompts) - len(todo)

    print(f"\n=== COMPLETE ===")
    print(f"Total: {len(prompts)} | Generated: {ok_count} | Skipped (existing): {skipped} | Failed: {fail_count}")

    # Write results
    with open("video/clips/_generation_results.json", "w") as f:
        json.dump({
            "total": len(prompts),
            "generated": ok_count,
            "skipped": skipped,
            "failed": fail_count,
            "results": sorted(results, key=lambda x: x["sequence_index"])
        }, f, indent=2)

    # Print failures
    failures = [r for r in results if r["status"] == "failed"]
    if failures:
        print("\nFailed clips:")
        for f in failures:
            print(f"  {f['sequence_index']:03d} {f['frame_id']}: {f.get('error', 'unknown')}")

    return 0 if fail_count == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
