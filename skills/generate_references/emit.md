# Output Shapes: Reference Generation (emit.md)

Outputs produced or updated by this skill:

## 1. Directory Structure
```
<project_dir>/references/
├── cast/
│   ├── cast_mei.png               # Base portrait (Soul 2)
│   ├── cast_mei.tag-mei.png       # Name-labeled plate
│   └── variants/
│       └── cast_mei_age_25.png    # Variant (GPT Image 2.5 Flare)
├── locations/
│   ├── loc_tea_house.png          # Primary environment plate
│   └── grids/
│       └── loc_tea_house_radial.png # Degree tour grid
├── props/
│   └── prop_bronze_mirror.png     # Prop render
└── catalog.pdf                    # 6-up / 9-up high-res contact sheet PDF
```

## 2. Production State Stamp (`graph/production_state.json`)
```json
{
  "artifacts": {
    "cast_mei": {
      "kind": "cast_image",
      "path": "references/cast/cast_mei.png",
      "labeled_path": "references/cast/cast_mei.tag-mei.png",
      "model": "text2image_soul_v2",
      "status": "completed",
      "timestamp": "2026-10-12T02:00:00Z"
    }
  }
}
```
