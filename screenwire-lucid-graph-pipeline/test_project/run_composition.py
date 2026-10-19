#!/usr/bin/env python
"""Composition Verifier - Frame Generation Orchestrator"""
import json, os, glob, subprocess, sys, time, datetime

SKILLS_DIR = os.environ.get('SKILLS_DIR', '')
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)

# State tracking
state = {
    "status": "running",
    "framesComposed": 0,
    "framesFailed": 0,
    "modelUsed": "nano-banana-2",
    "failoverTriggered": False,
    "consecutiveFailures": 0,
    "useSeedream": False,
    "completedAt": None,
    "failedFrames": [],
    "events": []
}

def log_event(msg):
    ts = datetime.datetime.now().isoformat()
    state["events"].append({"ts": ts, "msg": msg})
    print(f"[{ts}] {msg}")
    # Append to events.jsonl
    with open("logs/composition_verifier/events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts, "msg": msg}) + "\n")

def load_all_prompts():
    prompts = []
    for f in sorted(glob.glob('frames/prompts/f_*_image.json')):
        with open(f, encoding='utf-8') as fh:
            prompts.append(json.load(fh))
    return prompts

def get_deps(prompt):
    """Return list of frame deps (composed frame refs)"""
    return [r for r in prompt['ref_images'] if r.startswith('frames/composed/')]

def filter_existing_refs(ref_images):
    """Filter out refs that don't exist on disk"""
    existing = []
    for r in ref_images:
        if os.path.exists(r):
            existing.append(r)
    return existing

def generate_frame(prompt_data):
    """Generate a single frame using sw_generate_frame or sw_generate_frame_seedream"""
    fid = prompt_data['frame_id']
    prompt_text = prompt_data['prompt']
    size = prompt_data['size']
    out_path = prompt_data['out_path']

    # Filter refs to only existing files
    existing_refs = filter_existing_refs(prompt_data['ref_images'])
    refs_str = ','.join(existing_refs) if existing_refs else ''

    skill = 'sw_generate_frame_seedream' if state['useSeedream'] else 'sw_generate_frame'
    skill_path = os.path.join(SKILLS_DIR, skill)

    cmd = ['python', skill_path, '--prompt', prompt_text, '--size', size]
    if refs_str:
        cmd.extend(['--ref-images', refs_str])
    cmd.extend(['--out', out_path])

    log_event(f"Generating {fid} with {skill} ({len(existing_refs)} refs)")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180, encoding='utf-8', errors='replace')
        if result.returncode == 0 and os.path.exists(out_path):
            log_event(f"SUCCESS: {fid} -> {out_path}")
            state['consecutiveFailures'] = 0
            state['framesComposed'] += 1
            return True
        else:
            log_event(f"FAIL: {fid} rc={result.returncode} stderr={result.stderr[:200] if result.stderr else 'none'}")
            state['consecutiveFailures'] += 1

            # Check failover threshold
            if state['consecutiveFailures'] >= 3 and not state['useSeedream']:
                state['useSeedream'] = True
                state['failoverTriggered'] = True
                state['modelUsed'] = 'seedream'
                log_event("FAILOVER: Switching to sw_generate_frame_seedream after 3 consecutive failures")

            return False
    except subprocess.TimeoutExpired:
        log_event(f"TIMEOUT: {fid}")
        state['consecutiveFailures'] += 1
        if state['consecutiveFailures'] >= 3 and not state['useSeedream']:
            state['useSeedream'] = True
            state['failoverTriggered'] = True
            state['modelUsed'] = 'seedream'
            log_event("FAILOVER: Switching to sw_generate_frame_seedream after 3 consecutive failures")
        return False
    except Exception as e:
        log_event(f"ERROR: {fid} {str(e)}")
        state['consecutiveFailures'] += 1
        return False

def build_generation_order(prompts):
    """Build optimal generation order respecting dependencies"""
    # Separate into independent and dependent
    independent = []
    dependent_chains = {}

    for p in prompts:
        deps = get_deps(p)
        if not deps:
            independent.append(p)
        else:
            dependent_chains[p['frame_id']] = p

    # Build dependency chains
    # Chain: f_001 -> f_002
    # Chain: f_004 -> f_005
    # Chain: f_006 -> f_007 -> f_008 -> f_009 -> f_010 -> f_011 -> f_012 -> f_013
    # Chain: f_014 -> f_015 -> ... -> f_021

    return independent, dependent_chains

def generate_batch(frames, batch_label=""):
    """Generate a batch of frames (up to 10 concurrently via subprocess)"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    log_event(f"Starting batch {batch_label}: {len(frames)} frames")
    results = {}

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(generate_frame, f): f['frame_id'] for f in frames}
        for future in as_completed(futures):
            fid = futures[future]
            try:
                success = future.result()
                results[fid] = success
            except Exception as e:
                log_event(f"BATCH ERROR: {fid} {str(e)}")
                results[fid] = False

    return results

def update_manifest_batch(frame_results):
    """Update manifest for completed frames"""
    updates = []
    for fid, success in frame_results.items():
        if success:
            updates.append({
                "target": "frame",
                "frameId": fid,
                "set": {
                    "generatedImagePath": f"frames/composed/{fid}_gen.png",
                    "compositionVersion": 1,
                    "status": "image_composed"
                }
            })

    if updates:
        payload = json.dumps({"updates": updates})
        cmd = ['python', os.path.join(SKILLS_DIR, 'sw_queue_update'), '--payload', payload]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30, encoding='utf-8', errors='replace')
            log_event(f"Manifest updated for {len(updates)} frames: rc={result.returncode}")
        except Exception as e:
            log_event(f"Manifest update error: {str(e)}")

def retry_failed(prompt_data, max_retries=2):
    """Retry failed frame generation with correction hints"""
    fid = prompt_data['frame_id']
    for attempt in range(1, max_retries + 1):
        log_event(f"Retry {attempt}/{max_retries} for {fid}")
        success = generate_frame(prompt_data)
        if success:
            return True
    state['framesFailed'] += 1
    state['failedFrames'].append(fid)
    log_event(f"SKIP: {fid} after {max_retries} retries")
    return False

def main():
    log_event("Composition Verifier starting")

    prompts = load_all_prompts()
    log_event(f"Loaded {len(prompts)} frame prompts")

    independent, dependent = build_generation_order(prompts)
    log_event(f"Independent: {len(independent)}, Dependent: {len(dependent)}")

    # Phase 1: Generate all independent frames in batches of 10
    all_results = {}
    for i in range(0, len(independent), 10):
        batch = independent[i:i+10]
        batch_label = f"independent_{i//10 + 1}"
        results = generate_batch(batch, batch_label)
        all_results.update(results)

        # Retry failures
        for p in batch:
            if not results.get(p['frame_id'], False):
                retry_failed(p)

        # Update manifest after each batch
        update_manifest_batch(results)

    # Phase 2: Generate dependent frames in chain order
    # Chains ordered by dependency
    chains = [
        ['f_002'],  # depends on f_001
        ['f_005'],  # depends on f_004
        ['f_007'],  # depends on f_006
        ['f_008'],  # depends on f_007
        ['f_009'],  # depends on f_008
        ['f_010'],  # depends on f_009
        ['f_011'],  # depends on f_010
        ['f_012'],  # depends on f_011
        ['f_013'],  # depends on f_012
        ['f_015'],  # depends on f_014
        ['f_016'],  # depends on f_015
        ['f_017'],  # depends on f_016
        ['f_018'],  # depends on f_017
        ['f_019'],  # depends on f_018
        ['f_020'],  # depends on f_019
        ['f_021'],  # depends on f_020
    ]

    dep_lookup = {p['frame_id']: p for p in prompts}

    for chain in chains:
        for fid in chain:
            if fid in dep_lookup:
                p = dep_lookup[fid]
                success = generate_frame(p)
                if not success:
                    retry_failed(p)
                update_manifest_batch({fid: success or fid not in state['failedFrames']})

    # Final state
    state['status'] = 'complete'
    state['completedAt'] = datetime.datetime.now().isoformat()

    # Write final state
    with open('logs/composition_verifier/state.json', 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=2)

    log_event(f"COMPLETE: {state['framesComposed']} composed, {state['framesFailed']} failed")

    # Print summary for the caller
    print(json.dumps({
        "framesComposed": state['framesComposed'],
        "framesFailed": state['framesFailed'],
        "modelUsed": state['modelUsed'],
        "failoverTriggered": state['failoverTriggered']
    }))

if __name__ == '__main__':
    main()
