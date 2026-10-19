import json, glob, os, subprocess
SKILLS = os.environ["SKILLS_DIR"]
updates = []
for pf in sorted(glob.glob("cast/prompts/*.json")):
    d = json.load(open(pf))
    updates.append({"target":"cast","castId":d["cast_id"],"set":{"compositePath":d["out_path"],"compositeStatus":"generated"}})
for pf in sorted(glob.glob("locations/prompts/*.json")):
    d = json.load(open(pf))
    updates.append({"target":"location","locationId":d["location_id"],"set":{"primaryImagePath":d["out_path"],"imageStatus":"generated"}})
for pf in sorted(glob.glob("props/prompts/*.json")):
    d = json.load(open(pf))
    updates.append({"target":"prop","propId":d["prop_id"],"set":{"imagePath":d["out_path"],"imageStatus":"generated"}})
payload = json.dumps({"updates": updates})
r = subprocess.run(["python", os.path.join(SKILLS,"sw_queue_update"), "--payload", payload], capture_output=True, text=True)
print(r.stdout); print(r.stderr)
