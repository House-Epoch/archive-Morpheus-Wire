# Output Shapes: Story Atom Intake (emit.md)

Any manual edits or automated authoring for this skill must strictly conform to the following schema molds:

## 1. `story_context.json`
```json
{
  "cast": {
    "cast_<slug>": {
      "cid": "cast_<slug>",
      "name": "Character Name",
      "description": "Visual identity description, age, clothing, physical traits",
      "age_id": "age_<slug>"
    }
  },
  "locations": {
    "loc_<slug>": {
      "cid": "loc_<slug>",
      "name": "Location Name",
      "description": "Architecture, environment, lighting, atmosphere",
      "sublocations": ["subloc_<slug>"]
    }
  },
  "props": {
    "prop_<slug>": {
      "cid": "prop_<slug>",
      "name": "Prop Name",
      "description": "Physical appearance, materials, scale, function"
    }
  },
  "events": [
    {
      "cid": "evt_<number>",
      "line": "Verbatim screenplay action line or narrative sentence",
      "characters": ["cast_<slug>"],
      "location": "loc_<slug>"
    }
  ]
}
```

## 2. `project_manifest.md`
Must begin with:
`# Project Manifest: <Project Name>`
followed by:
- `## Configuration` (`Scope`, `Visual Media Style`, `Aspect Ratio`, `Creative Freedom`)
- `## Stage Statuses` (all 8 stages listed)
- `## Story Atom Entities Roster` (cast, locations, props)
- `## Timeline & Cut Sequence`
- `## Media Assets on Disk`
