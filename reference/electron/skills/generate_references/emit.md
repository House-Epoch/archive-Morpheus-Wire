# Reference plates: shapes

Written by the stage. A plate's file name is its story id; the id is also what `redo` takes.

```
references/
├── cast/
│   ├── cast_courier.png                 # first image, name-tagged, 3:4
│   ├── age_courier_teen.png             # another age, edited from cast_courier.png
│   └── state_courier_wet.png            # a wardrobe/condition state, edited from cast_courier.png
├── props/
│   ├── prop_ai_voice_core.png           # first image, 1:1
│   └── mode_voice_core_active.png       # a mode, edited from the prop's plate
├── locations/
│   ├── loc_night_market.png             # wide establishing plate, 16:9
│   ├── subloc_night_market_voice_stall.png
│   ├── loc_night_market_tour.png        # 2×3 degree-view tour, 21:9
│   └── views/loc_night_market_<rad|orb>_<000|060|120|180|240|300>.png
├── style/moodboard.png                  # from media_style_moodboard
├── notes.json                           # you write it: {"cast_old_keeper": "navy wool coat"}, added to that plate's prompt
├── dropbox/                             # the creator's dropped files
└── catalog.pdf                          # contact sheet of every plate, rebuilt after the stage
```

`story_context.json` then points each person, place and prop's `reference_image` at its first image.
