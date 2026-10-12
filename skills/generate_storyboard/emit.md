# Output Shapes: Storyboard Pre-Vis (emit.md)

Outputs produced or updated by this skill:

## 1. Composed Frame Files
`<project_dir>/frames/composed/frame_<number>.png` (PNG images matching project aspect ratio).

## 2. Storyboard PDF Deliverable
`<project_dir>/frames/storyboard.pdf` (Paged US-Letter PDF with 6-up / 8-up cells).

## 3. Shot Metadata Schema (`frames/frame_<id>.json`)
```json
{
  "frame_id": "frame_0001",
  "scene_id": "scene_001",
  "shot_number": 1,
  "timestamp": "00:00 - 00:03",
  "duration_sec": 3.0,
  "blocking": "Elena enters frame left walking toward center; holding plasma torch low at right hip",
  "dialogue": [
    {
      "speaker": "Elena",
      "line": "Power's still on in here."
    }
  ],
  "image_path": "frames/composed/frame_0001.png",
  "references_attached": [
    "references/cast/cast_elena.tag-elena.png",
    "references/locations/loc_control_room.png"
  ]
}
```
