# Director Boards: shapes

Written by the stage; `python -m cli.morpheus_cli boards <project> --json` prints the same data before rendering.

```
frames/
├── director_boards/
│   ├── board_01.png                 # the board, 16:9, 4k
│   ├── board_01.json                # the board's data (below)
│   ├── board_01.video_prompt.txt    # written when its clip is rendered
│   └── cells/board_01_S01.png … board_01_S06.png   # the six storyboard frames
└── storyboard.pdf                   # every board, one per page
```

## `board_NN.json`
```json
{
  "id": "board_01", "index": 1, "moments": ["chr_0002", "chr_0007"], "duration": 10.0,
  "place": "the night market", "place_description": "...", "lighting": "...",
  "cast": [{ "letter": "A", "id": "cast_courier", "name": "The Courier", "state": "rain-soaked", "description": "..." }],
  "props": [{ "id": "prop_ai_voice_core", "name": "the AI voice core", "state": "active" }],
  "shots": [
    { "id": "S01", "start": 0.0, "end": 1.67, "moment": "chr_0002", "action": "...",
      "size": "wide establishing", "angle": "eye level", "movement": "slow push-in", "camera": "C1",
      "positions": ["A1"], "dialogue": [{ "speaker": "The Courier", "line": "...", "voice": "breathless whisper", "on_screen": "yes" }],
      "continuity": "The Courier: rain-soaked" }
  ],
  "references": ["references/cast/state_courier_wet.png", "references/locations/loc_night_market.png",
                 "references/locations/loc_night_market_tour.png", "references/style/moodboard.png"]
}
```
