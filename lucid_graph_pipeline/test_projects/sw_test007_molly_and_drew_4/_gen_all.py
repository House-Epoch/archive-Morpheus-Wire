import json, os, subprocess, sys, glob

SKILLS = os.environ.get("SKILLS_DIR")
GEN = os.path.join(SKILLS, "sw_generate_image")

groups = [
    ("cast/prompts/*.json", "cast"),
    ("locations/prompts/*.json", "location"),
    ("props/prompts/*.json", "prop"),
]

results = {"generated": [], "failed": [], "skipped": []}
for pattern, kind in groups:
    for pf in sorted(glob.glob(pattern)):
        with open(pf) as f:
            d = json.load(f)
        out = d["out_path"]
        if os.path.exists(out):
            results["skipped"].append(out)
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        cmd = ["python", GEN, "--prompt", d["prompt"], "--size", d.get("size","landscape_16_9"), "--out", out]
        print(f"GEN {kind} -> {out}", flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(out):
            results["generated"].append(out)
        else:
            results["failed"].append({"out": out, "stdout": r.stdout[-500:], "stderr": r.stderr[-500:]})
            print("FAIL", r.stdout[-300:], r.stderr[-300:], flush=True)

with open("_gen_all_results.json","w") as f:
    json.dump(results, f, indent=2)
print("DONE", len(results["generated"]), "gen,", len(results["failed"]), "fail,", len(results["skipped"]), "skip")
