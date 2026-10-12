# Story Atom intake: shapes

## `source_files/pitch.md` (you write it)
Plain Markdown prose: the story as agreed. Title line, then the premise, the people, the places and the beats in
order. No front matter.

## `source_files/onboarding_config.json` (only to add a source file)
Add the relative path of any extra source document to `sourceFiles`; leave every other key as it is.
```json
{ "sourceFiles": ["source_files/pitch.md", "source_files/script.md"] }
```

## `story_context.json` (written by the world stage; read it, do not hand-edit)
```json
{
  "project_id": "proj_...", "name": "...", "scope": "trailer", "media_style": "chiaroscuro_live", "aspect_ratio": "16:9",
  "cast":      { "cast_courier": { "cid": "cast_courier", "name": "The Courier", "description": "...", "age_id": "age_courier_adult",
                                   "eyes": "...", "hair": "...", "skin": "...", "clothing": "...", "role": "...", "reference_image": "references/cast/cast_courier.png" } },
  "locations": { "loc_night_market": { "cid": "loc_night_market", "name": "the night market", "description": "...", "lighting": "..." } },
  "props":     { "prop_ai_voice_core": { "cid": "prop_ai_voice_core", "name": "the AI voice core", "description": "..." } },
  "events": [
    { "cid": "chr_0002", "seq": 2, "line": "cast_courier unlatches the jig to extract prop_ai_voice_core at subloc_night_market_voice_stall",
      "location_id": null, "participants": ["cast_courier", "subloc_night_market_voice_stall", "prop_ai_voice_core"],
      "cast_ids": ["cast_courier"], "prop_ids": ["prop_ai_voice_core"], "dialogue": [{ "cid": "dlg_0001" }], "movement_notes": "" }
  ],
  "variants": {
    "state_courier_wet": { "cid": "state_courier_wet", "kind": "wardrobe_state", "owner": "cast_courier",
                           "name": "rain-soaked", "wardrobe": "...", "condition": "...",
                           "applies": ["chr_0002", "chr_0003"] },
    "age_courier_teen":  { "cid": "age_courier_teen", "kind": "age", "owner": "cast_courier", "name": "...",
                           "band": "teen", "face": "...", "build": "...", "applies": [] },
    "mode_voice_core_active": { "cid": "mode_voice_core_active", "kind": "prop_mode", "owner": "prop_ai_voice_core",
                                "name": "active", "appearance": "...", "applies": ["chr_0002"] },
    "subloc_night_market_voice_stall": { "cid": "subloc_night_market_voice_stall", "kind": "sublocation",
                                         "owner": "loc_night_market", "name": "the voice stall", "applies": [] }
  },
  "dialogue": [
    { "cid": "dlg_0001", "kind": "dialogue", "speaker_id": "cast_courier", "speaker_name": "The Courier",
      "text": "...", "delivery": "...", "tone": "...", "on_screen": true, "moments": ["chr_0002"] }
  ]
}
```

Variant `kind` is one of `wardrobe_state` (`state_`), `age` (`age_`), `prop_mode` (`mode_`), `sublocation`
(`subloc_`), `state_trigger` (`state_trigger_`). `applies` lists the moments the variant is authored for; the
references stage renders one plate per variant and every board picks the variant its moment calls for.
Dialogue `kind` is `dialogue` (`dlg_`) or `expanded_dialogue` (`dlgx_`).
