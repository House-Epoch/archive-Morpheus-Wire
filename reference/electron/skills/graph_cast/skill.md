---
name: graph_cast
description: Build and expand the project's Story Atom node graph live during conversation so character bubbles, world details, locations, props, variants, and field satellites grow visibly in the Project tab.
---

# Live Story & Cast Graphing

**When:** Every time the creator introduces or refines a character, place, prop, world rule, wardrobe/state variant, relationship, or story beat in conversation — both *before* Story Atom runs and *after* Story Atom has authored the full graph.

The Project tab renders an interactive Obsidian-style graphical node canvas (`authoredGraph` + `authoredEdges`). Each character, location, prop, world/synopsis node, variant (`state_`, `age_`, `mode_`, `subloc_`), and beat (`chr_`, `dlg_`) appears as a bubble with its name and extends outward to satellite bubbles for every field (`role`, `archetype`, `appearance`, `wardrobe`, `voice`, `backstory`, `motivations`, `atmosphere`, `lighting`, `function`, etc.). Clicking any bubble opens a detail modal showing all its fields, reference plates, prose body, and connected nodes.

## How to Graph Nodes Live

### 1. Via `morpheus-actions` in your reply (preferred during chat)
Include one or more `graph_node` actions in your `morpheus-actions` block whenever new story details are learned or changed:

```json
{
  "type": "graph_node",
  "cid": "cast_elena",
  "node_type": "cast",
  "fields": {
    "name": "Elena Vance",
    "role": "Protagonist",
    "archetype": "Disgraced Chrono-Navigator",
    "appearance": "Late 20s, sharp hazel eyes, close-cropped silver-streaked hair, faint brass burn scar on left wrist",
    "wardrobe": "Weathered navy oilskin trench coat over a high-collar charcoal tunic",
    "voice": "Measured contralto, dry and unhurried",
    "motivations": "Recover the stolen resonance cylinder before the harbour lock floods",
    "backstory": "Former lead cartographer of the Meridian Guild"
  },
  "body": "Elena moves with the quiet economy of someone who has timed every corridor.",
  "edges": [
    {"to_cid": "loc_harbour_lock", "type": "frequents"},
    {"to_cid": "prop_resonance_cylinder", "type": "seeks"}
  ]
}
```

You can also batch multiple nodes in one action using `"nodes": [ ... ]`.

### 2. Via CLI or MCP tool (when working in the terminal)
- CLI:
  ```bash
  python -m cli.morpheus_cli graph-node <project_dir> cast_elena --type cast --name "Elena Vance" --fields '{"role":"Protagonist","appearance":"Late 20s, hazel eyes","wardrobe":"Navy oilskin coat"}' --edge loc_harbour_lock:frequents --json
  ```
- MCP: `morpheus_graph_node` or `morpheus_update_story_node`.

## Node CID Prefixes & Field Satellites
- `cast_<slug>` (`cast`): `name`, `role`, `archetype`, `age`, `appearance`, `hair`, `eyes`, `skin`, `wardrobe`, `voice`, `personality`, `backstory`, `motivations`, `relationships`, `reference_image`
- `loc_<slug>` (`location`): `name`, `description`, `atmosphere`, `lighting`, `architecture`, `time_of_day`, `weather`, `reference_image`
- `prop_<slug>` (`prop`): `name`, `description`, `material`, `function`, `owner`, `condition`, `reference_image`
- `syn_01` / `world_<slug>` / `aes_<slug>` (`syn` / `world` / `aes`): `name`, `premise`, `synopsis`, `themes`, `tone`, `palette`, `camera_style`
- `state_<cast>_<slug>` / `age_<cast>_<slug>` (`state` / `age`): `name`, `parent_cid`, `wardrobe`, `condition`, `trigger`, `reference_image`
- `mode_<prop>_<slug>` / `subloc_<loc>_<slug>` (`mode` / `subloc`): `name`, `parent_cid`, `description`, `lighting`, `reference_image`
- `chr_<nnnn>` (`chr`): `seq`, `line`, `location`, `cast`, `props`, `beat`

## Assigning Creator-Uploaded Images Directly to Graph Nodes
When the creator drops a portrait, location photo, or prop image into chat (`references/dropbox/...`):
1. **Describe the image in text** in `fields` (`appearance`, `hair`, `eyes`, `skin`, `wardrobe`, `description`) and in `source_files/pitch.md` so Story Atom receives pure text.
2. **Pass `"reference_image": "references/dropbox/<file>"` on `graph_node`** (or emit `{"type": "swap_plate", "cid": "cast_...", "path": "references/dropbox/<file>"}`). Morpheus automatically installs the image as `references/<kind>/<cid>.png` (and keeps `<cid>_source.png` as the identity base) without routing the image to Story Atom.

