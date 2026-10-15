# Story Atom: shapes

## `source_files/pitch.md` (your notes)
Plain Markdown prose: the story as you and the creator understand it. A title line, then the premise, the people,
the places, the beats in order, and a short notes section (tone, constraints, what must or must not happen). No
front matter. Story Atom reads it beside the full conversation and the creator's uploads.

## The launch form: `source_files/onboarding_config.json`
The studio keeps it in step with the brief (`update_brief` sets `projectScope`, `mediaStyle`, `aspectRatio` and the
`conversationContext`). `launch_story_atom` sets the rest before Story Atom runs:

| Form field | Action field | Values |
|---|---|---|
| `creativeFreedom` | `creative_freedom` | `strict` (only what the source says), `balanced`, `creative` (Story Atom may invent) |
| `expandPrompt` | `expand_prompt` | `true` when the source is a thin idea that Story Atom should expand first (not with `strict`) |
| `dialoguePolicy` | `dialogue_policy` | how faithfully spoken lines follow the source, in words |

`sourceFiles` and `source_files/source_index.json` are written by the studio at launch: your notes, the
conversation (`source_files/conversation.md`) and every creator upload under `references/dropbox/`, each a
canonical source. Do not edit them by hand.
```json
{
  "projectScope": "trailer", "mediaStyle": "live_clear", "aspectRatio": "16:9",
  "creativeFreedom": "balanced", "expandPrompt": false,
  "dialoguePolicy": "Minor re-phrasing for natural delivery only.",
  "sourceFiles": ["source_files/pitch.md", "source_files/conversation.md", "references/dropbox/script.pdf"],
  "conversationContext": { "premise": "...", "agreed_duration_seconds": 8.0, "look": "..." }
}
```

## The graph: `story_atom/proj_*/store.db`
Story Atom's graph of record. Every later skill reads it: references build their prompts from its nodes, Director
Boards take their moments, people, places, props, states and dialogue from it, and so does every clip.

## `story_context.json` (written by Story Atom; read it, never hand-edit)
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
