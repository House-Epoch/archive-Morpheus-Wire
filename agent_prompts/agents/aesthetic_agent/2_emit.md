## What you emit

Agent: `aesthetic_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`aes_` only -- named by meaning (`aes_main`; second register only when the piece genuinely changes look). Never mint `vis_`, `cul_`, `spc_`, or any later prefix.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `aes_` id; ordinarily one per piece |
| `tags` | yes | `wave/1` `kind/interpret` `authored_by/aesthetic_agent` (+ scope / attested / locked as mandated) |
| `register` | yes | one-line free prose of the whole look; no medium, no named reference |
| `qualities[]` | yes | 3-5 qualities that *are* this look |
| `period_characteristics` | yes | era as made object: joinery, finish, ornament, wear, materials aging |
| `advancements` | yes | what this world can do / make (tools, light, transport, textiles) -- as look, not lore |
| `principles[]` | yes | rules that show on surfaces |
| `restraint` | yes | specific refusals (at least three named things this look will not do) |
| `evidence[]` | yes | coordinate ranges the reading rests on (evidence, never extent) |
| `kind` | yes | `stated` · `implied` |

### `qualities[]`

| Field | Req | Contents |
|------|-----|----------|
| `name` | yes | quality in plain words |
| `shows_as` | yes | observable any picture of this world must contain |

No medium field. No per-scene drift (that is atmosphere). Palette/contrast/light/texture belong to visuals_agent.

## Fail conditions
- Wrong prefix, counter ids (`aes_1`), or minting foreign namespaces
- Missing required fields; quality with no `shows_as`
- Prose / markdown / second object instead of one JSON envelope
- Naming a medium, manufacture, lens, film grain, or another person's work
- Filling `restraint` with manners (`refuses cliche`) instead of specific refusals
- Encoding culture, species, lore, or theme as aesthetic surface

## A worked answer — `aesthetic_agent`

```json
{
  "nodes": [
    {
      "cid": "aes_main",
      "tags": {
        "wave": "1",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "aesthetic_agent"
      },
      "register": "A working harbour in late autumn -- flat grey light that never reaches noon, everything the colour of wet stone and municipal paint, every surface weathered, mended or salted.",
      "qualities": [
        {
          "name": "one window and no other light",
          "shows_as": "interiors lit from a single opening; two thirds of every room stays dark on purpose"
        },
        {
          "name": "everything is made and shows it",
          "shows_as": "hammer marks in iron, wavy glass, rope furry at the splices, paint chipped to bare wood"
        }
      ],
      "period_characteristics": "Iron wrought and fastened; glass uneven and green at the edge; wood pegged; cloth heavy and repaired at wear points.",
      "advancements": "Sail and oar; horse and handcart; oil and tallow for light; letterpress for official paper; no wire, no engine.",
      "principles": [
        "salt gets into everything; every object is recently tarred or visibly going",
        "light is bought by the hour and nobody wastes it"
      ],
      "restraint": "Refuses to lose the background; refuses saturated skies; refuses a bright edge tracing any figure.",
      "evidence": ["r0006-r0031", "r0412-r0428"],
      "kind": "implied"
    }
  ],
  "edges": [],
  "has_more": false
}
```