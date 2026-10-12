# Output Shapes: Direct Video Clip (emit.md)

Outputs produced or updated by this skill:

## 1. Video Directory Structure
```
<project_dir>/video/
├── clips/
│   ├── clip_0001.mp4              # Rendered Seedance 2.5 clip
│   └── clip_0002.mp4
├── takes/
│   └── clip_0001_take2_spliced.mp4 # Spliced surgical correction
└── master_timeline.mp4            # Final stitched cut with audio muxed
```

## 2. Surgical Edit Receipt Schema
```json
{
  "status": "spliced",
  "clip_id": "clip_0001",
  "take": 2,
  "edit_range_sec": [1.2, 2.8],
  "handle_sec": 0.5,
  "model": "seedance_2_5",
  "resolution": "480p",
  "bitrate": "standard",
  "audio_preserved": true,
  "output_path": "video/takes/clip_0001_take2_spliced.mp4"
}
```
