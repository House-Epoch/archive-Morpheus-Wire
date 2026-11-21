#!/usr/bin/env python
"""Batch frame generation orchestrator for composition_verifier.
Generates all frames in dependency-aware batches of up to 10 concurrent processes.
"""
import json
import glob
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

SKILLS_DIR = os.environ.get("SKILLS_DIR", "")
PROJECT_DIR = os.getcwd()
PROMPTS_DIR = os.path.join(PROJECT_DIR, "frames", "prompts")
EVENTS_LOG = os.path.join(PROJECT_DIR, "logs", "composition_verifier", "events.jsonl")
STATE_FILE = os.path.join(PROJECT_DIR, "logs", "composition_verifier", "state.json")

# Model failover tracking
USE_SEEDREAM = False
CONSECUTIVE_FAILURES = 0
FAILOVER_THRESHOLD = 3

os.makedirs(os.path.dirname(EVENTS_LOG), exist_ok=True)


def log_event(event_type, data):
    entry = {"ts": datetime.now(timezone.utc).isoformat(), "type": event_type, **data}
    with open(EVENTS_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_frame(frame_id):
    path = os.path.join(PROMPTS_DIR, f"{frame_id}_image.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def generate_frame(frame_data, use_seedream=False):
    """Call sw_generate_frame or sw_generate_frame_seedream."""
    skill = "sw_generate_frame_seedream" if use_seedream else "sw_generate_frame"
    skill_path = os.path.join(SKILLS_DIR, skill)

    prompt = frame_data["prompt"]
    size = frame_data["size"]
    out_path = frame_data["out_path"]
    ref_images = ",".join(frame_data["ref_images"])

    cmd = [
        sys.executable, skill_path,
        "--prompt", prompt,
        "--size", size,
        "--out", out_path,
    ]
    if ref_images:
        cmd.extend(["--ref-images", ref_images])

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=200,
            cwd=PROJECT_DIR, encoding="utf-8", errors="replace"
        )
        if result.returncode == 0 and "SUCCESS" in result.stdout:
            return {"status": "success", "frame_id": frame_data["frame_id"], "out": out_path, "stdout": result.stdout.strip()}
        else:
            return {"status": "failed", "frame_id": frame_data["frame_id"], "out": out_path,
                    "stdout": result.stdout.strip(), "stderr": result.stderr.strip(), "rc": result.returncode}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "frame_id": frame_data["frame_id"], "out": out_path}
    except Exception as e:
        return {"status": "error", "frame_id": frame_data["frame_id"], "out": out_path, "error": str(e)}


def build_batches():
    """Build dependency-aware batches of up to 10."""
    frames = {}
    for f in sorted(glob.glob(os.path.join(PROMPTS_DIR, "f_*_image.json"))):
        with open(f, encoding="utf-8") as fh:
            data = json.load(fh)
            fid = data["frame_id"]
            deps = [r.split("/")[-1].replace("_gen.png", "") for r in data["ref_images"] if r.startswith("frames/composed/")]
            frames[fid] = {"deps": deps, "data": data}

    generated = set()
    batches = []
    remaining = set(frames.keys())

    while remaining:
        ready = sorted([fid for fid in remaining if all(d in generated for d in frames[fid]["deps"])])
        if not ready:
            print(f"ERROR: Unresolvable deps for {remaining}")
            break
        batch = ready[:10]
        batches.append([(fid, frames[fid]["data"]) for fid in batch])
        for fid in batch:
            generated.add(fid)
            remaining.discard(fid)

    return batches


def run_batch(batch, batch_num, use_seedream):
    """Run a batch of up to 10 frames concurrently."""
    global CONSECUTIVE_FAILURES, USE_SEEDREAM

    print(f"\n{'='*60}")
    print(f"BATCH {batch_num}: Generating {len(batch)} frames {'(seedream)' if use_seedream else '(nano-banana-2)'}")
    print(f"  Frames: {[fid for fid, _ in batch]}")
    print(f"{'='*60}")

    results = {}
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {}
        for fid, data in batch:
            future = executor.submit(generate_frame, data, use_seedream)
            futures[future] = fid

        for future in as_completed(futures):
            fid = futures[future]
            result = future.result()
            results[fid] = result

            if result["status"] == "success":
                CONSECUTIVE_FAILURES = 0
                print(f"  OK {fid} -> {result['out']}")
                log_event("frame_generated", {"frame_id": fid, "model": "seedream" if use_seedream else "nano-banana-2"})
            else:
                CONSECUTIVE_FAILURES += 1
                print(f"  FAIL {fid} (consecutive: {CONSECUTIVE_FAILURES})")
                print(f"    stdout: {result.get('stdout', '')[:200]}")
                print(f"    stderr: {result.get('stderr', '')[:200]}")
                log_event("frame_failed", {"frame_id": fid, "reason": result.get("stderr", result.get("error", "unknown"))[:300]})

                # Failover check
                if CONSECUTIVE_FAILURES >= FAILOVER_THRESHOLD and not USE_SEEDREAM:
                    USE_SEEDREAM = True
                    print(f"\n  FAILOVER: Switching to seedream after {CONSECUTIVE_FAILURES} consecutive failures")
                    log_event("model_failover", {"from": "nano-banana-2", "to": "seedream", "trigger_count": CONSECUTIVE_FAILURES})

    return results


def main():
    print(f"Composition Verifier — Frame Generation Orchestrator")
    print(f"Project: {PROJECT_DIR}")
    print(f"Skills: {SKILLS_DIR}")
    start = time.time()

    batches = build_batches()
    total = sum(len(b) for b in batches)
    print(f"\nTotal frames: {total} in {len(batches)} batches")

    all_results = {}
    succeeded = 0
    failed = 0

    for i, batch in enumerate(batches, 1):
        results = run_batch(batch, i, USE_SEEDREAM)
        all_results.update(results)

        for fid, r in results.items():
            if r["status"] == "success":
                succeeded += 1
            else:
                failed += 1

        print(f"  Batch {i} complete. Running total: {succeeded} ok, {failed} failed")

    elapsed = time.time() - start
    print(f"\n{'='*60}")
    print(f"GENERATION COMPLETE: {succeeded}/{total} succeeded, {failed} failed in {elapsed:.1f}s")
    print(f"Model used: {'seedream' if USE_SEEDREAM else 'nano-banana-2'}")

    # Write summary for post-processing
    summary = {
        "total": total,
        "succeeded": succeeded,
        "failed": failed,
        "elapsed_seconds": round(elapsed, 1),
        "model_used": "seedream" if USE_SEEDREAM else "nano-banana-2",
        "failover_triggered": USE_SEEDREAM,
        "results": {fid: r["status"] for fid, r in sorted(all_results.items())}
    }
    with open(os.path.join(PROJECT_DIR, "logs", "composition_verifier", "generation_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
