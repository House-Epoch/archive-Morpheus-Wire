## What you emit

Agent: `atmosphere_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Mint nothing. Patch only `frame_` or `panel_` picture nodes. Owned fields: `light` and `weather` only. Never patch `scene_` / `page_` / `cut_`. Chunk-level keys ride under `value.chunk` on the chunk's first picture.

## Field contract

Patch envelope row: `{cid, field, value}` where `field` is `light` or `weather`.

### `field: "light"` -- `value` keys

| Field | Req | Contents |
|------|-----|----------|
| `hour` | yes | time-of-day the light is doing (inherit for windowless interiors) |
| `light` | yes | sources, quality, direction, hardness |
| `shadow` | yes | what shadows do, how deep |
| `temperature` | yes | as shown on bodies/surfaces |
| `air` | yes | dust/smoke/mist/clarity |
| `mood` | yes | emotional register of the light -- one line |
| `palette_shift` | yes | how condition bends existing `vis_` roles (never rename roles) |
| `inherited_from` | yes | per-channel layer: room / chunk / chr_ hour / frame |
| `chunk` | first picture | `{scene_condition, progression}` (+ optional continuity note) |

### `field: "weather"` -- `value` keys

| Field | Req | Contents |
|------|-----|----------|
| `weather` | yes | condition + visible vs felt in this frame |
| `inherited_from` | yes | layer that supplied weather |
| `chunk` | first picture | `{scene_condition, progression}` |

Do not use `hour` / `mood` / `scene_condition` / `progression` as the patch `field` name.

## Fail conditions
- Patching any field but `light`/`weather`, or any target but `frame_` / `panel_`
- Leaving any picture in this chunk without both a `light` and a `weather` row
- Empty `hour` on any `light` patch, including windowless interiors
- Weather-as-mood decoration; contradicting attested source/`chr_` hour
- Rewriting wrap fixtures; restaging bodies; writing sound
- Inventing `vis_` roles
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `atmosphere_agent`

```json
{
  "patches": [
    {
      "cid": "frame_scene_0012_0001",
      "field": "light",
      "value": {
        "hour": "about four in the afternoon",
        "light": "Brass lamp above/behind the hand as key; high window cold fill.",
        "shadow": "Hard short under the fingers onto the cover.",
        "temperature": "Cold blotching on the back of the hand.",
        "air": "Clear.",
        "mood": "Interrogative -- one warm object, little else lit.",
        "palette_shift": "Accent strongest on the clasp; ground absent indoors.",
        "inherited_from": {
          "hour": "the chunk",
          "light": "the room",
          "shadow": "the room",
          "temperature": "the chr_0031 hour",
          "air": "the room",
          "mood": "the frame",
          "palette_shift": "the room"
        },
        "chunk": {
          "scene_condition": "Late afternoon after a squall; lamp lit early.",
          "progression": "Daylight from the high window drops; lamp wins by frame_scene_0012_0002."
        }
      }
    },
    {
      "cid": "frame_scene_0012_0001",
      "field": "weather",
      "value": {
        "weather": "Squall felt not seen -- wet on the cover, cold on the hand.",
        "inherited_from": {"weather": "the chunk"},
        "chunk": {
          "scene_condition": "Squall passing; audible/felt; visible only at the high window.",
          "progression": "Rain eases across the chunk."
        }
      }
    },
    {
      "cid": "frame_scene_0012_0002",
      "field": "light",
      "value": {
        "hour": "about four in the afternoon",
        "light": "Same lamp; Sett's face takes the cold window fill.",
        "shadow": "Eye sockets deep; cheek toward the door unlit.",
        "temperature": "Cold on the near cheek.",
        "air": "Clear.",
        "mood": "The answer lands; the lamp is no longer the question.",
        "palette_shift": "Accent leaves the clasp; grey on the door boards.",
        "inherited_from": {
          "hour": "the chunk",
          "light": "the room",
          "shadow": "the frame",
          "temperature": "the chunk",
          "air": "the room",
          "mood": "the frame",
          "palette_shift": "the frame"
        }
      }
    },
    {
      "cid": "frame_scene_0012_0002",
      "field": "weather",
      "value": {
        "weather": "Squall still felt, not seen -- same pane, quieter.",
        "inherited_from": {"weather": "the chunk"}
      }
    }
  ],
  "has_more": false
}
```