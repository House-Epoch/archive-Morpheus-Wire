# fix_manifest.py — Rebuild manifest from current graph state
import json

manifest = json.load(open(os.path.join(PROJECT_DIR, "project_manifest.json")))

# Rebuild cast from graph
manifest["cast"] = []
for cid, cast in sorted(graph.cast.items()):
    manifest["cast"].append({
        "castId": cid,
        "name": cast.name,
        "role": cast.role.value if hasattr(cast.role, 'value') else cast.role,
        "profilePath": f"cast/{cid}.json",
        "compositePath": None,
        "voiceProfilePath": None,
    })

# Rebuild locations
manifest["locations"] = []
for lid, loc in sorted(graph.locations.items()):
    manifest["locations"].append({
        "locationId": lid,
        "name": loc.name,
        "profilePath": f"locations/{lid}.json",
        "imagePath": None,
    })

# Rebuild props
manifest["props"] = []
for pid, prop in sorted(graph.props.items()):
    manifest["props"].append({
        "propId": pid,
        "name": prop.name,
        "profilePath": f"props/{pid}.json",
        "imagePath": None,
    })

# Rebuild frames
manifest["frames"] = []
for fid in graph.frame_order:
    frame = graph.frames[fid]
    manifest["frames"].append({
        "frameId": fid,
        "sceneId": frame.scene_id,
        "formulaTag": frame.formula_tag.value if frame.formula_tag and hasattr(frame.formula_tag, 'value') else str(frame.formula_tag) if frame.formula_tag else None,
        "imagePath": f"frames/composed/{fid}_gen.png",
        "videoPath": None,
        "status": "pending",
    })

with open(os.path.join(PROJECT_DIR, "project_manifest.json"), "w") as f:
    json.dump(manifest, f, indent=2)

print(f"Manifest rebuilt: {len(manifest['cast'])} cast, {len(manifest['locations'])} locations, {len(manifest['props'])} props, {len(manifest['frames'])} frames")
