# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `choreography_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`cho_` only -- ordinal journey order, zero-padded four (`cho_0001`). Never mint `chr_`, `cast_`, `xtr_`, `crd_`, `loc_`, `subloc_`, `prop_`. One call owns the whole namespace.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cho_0044` -- source-order ordinal |
| `actors[]` | yes | `cast_` / `xtr_` / `crd_` this position or traversal is about |
| `place` | cond | `loc_` / `subloc_` for a stationary position |
| `relation` | cond | where they are inside the place (story-space, not camera) |
| `from` / `to` | cond | places a traversal runs between |
| `path` | cond | what connects `from` to `to` |
| `co_present[]` | yes | who else is there (include extras/crowds) |
| `activity` | no | posture/basic activity when it establishes the next physical state |
| `in_motion` | yes | true when speech continues while people move |
| `attested` | yes | `stated` · `implied` · `required` · `authored` |
| `source_quote` | cond | nonempty unique contiguous verbatim excerpt from SOURCE when `attested` is `stated` or `implied`; preserve words, case and punctuation, allowing only line-wrap whitespace differences |
| `warrant` | cond | why this journey is the faithful realization; **required** on `authored` |
| `authored_from[]` | cond | existing `cho_` / `loc_` / `subloc_` / identity ids this journey is built from; **required** on `authored` |
| `evidence[]` | yes | existing graph ids (`spk_`, flanking `cho_` for required; `authored_from` ids may repeat here); source_quote supplies source evidence |

Order nodes as the story-space journey, not as a mere source-row extract.

The source-anchor contract is `storyatom.source_anchor/v1`. The runtime, not
you, owns `extent` and `source_anchor_receipt`: emit neither field. It resolves
your unchanged source_quote against the canonical request grid and rejects
absent or repeated quotes. Include enough surrounding original words to make
the excerpt unique, within a single source file. Never quote a registry,
expanded story, role instruction, or worked example as original source.
If a journey is constructed between attested
positions, use `required` or `authored` with the required provenance fields;
give that construction neither source_quote nor extent. The quotes in the
worked answer below illustrate JSON shape only and are not this source.

- `stated` = directly established
- `implied` = strongly inferable
- `required` = minimal continuity bridge. Thinnest claim: crossing happened.
- `authored` = deliberately constructed spatial/story journey under the active creative-freedom tier, through **existing** world pieces. Do not invent foreign entities or rewrite canonical outcome.

## A worked answer — `choreography_agent`

```json
{
  "nodes": [
    {
      "cid": "cho_0041",
      "actors": ["cast_lyra", "cast_sett"],
      "place": "subloc_kitchen",
      "relation": "Lyra at the far side of the table, Sett between her and the hall door.",
      "co_present": ["cast_lyra", "cast_sett"],
      "activity": "Both standing. Neither sits down.",
      "in_motion": false,
      "attested": "stated",
      "source_quote": "Lyra stood at the far side of the table. Sett stood between her and the hall door.",
      "evidence": ["spk_dlg_0088_0001", "spk_dlg_0089_0001"]
    },
    {
      "cid": "cho_0042",
      "actors": ["cast_lyra", "cast_sett"],
      "from": "subloc_kitchen",
      "to": "subloc_hall",
      "path": "Through the kitchen door into the hall, Sett following.",
      "relation": "Still facing each other as Lyra backs out first.",
      "co_present": ["cast_lyra", "cast_sett"],
      "in_motion": true,
      "attested": "implied",
      "source_quote": "Lyra backed through the kitchen door into the hall, and Sett followed.",
      "evidence": ["spk_dlg_0090_0001", "spk_dlg_0091_0001"]
    },
    {
      "cid": "cho_0043",
      "actors": ["cast_lyra"],
      "from": "subloc_hall",
      "to": "subloc_bathroom",
      "path": "Across the hall and through the bathroom door.",
      "co_present": [],
      "in_motion": false,
      "attested": "required",
      "evidence": ["cho_0042", "cho_0044"]
    },
    {
      "cid": "cho_0044",
      "actors": ["cast_lyra"],
      "place": "subloc_bathroom",
      "relation": "At the sink, facing it.",
      "activity": "Leaning on the sink, both hands on its edge.",
      "co_present": [],
      "in_motion": false,
      "attested": "stated",
      "source_quote": "She leaned on the bathroom sink, both hands on its edge.",
      "evidence": []
    },
    {
      "cid": "cho_0045",
      "actors": ["cast_bowen"],
      "from": "loc_martonis",
      "to": "loc_united_western",
      "path": "Leaves Martoni's, crosses nighttime Hollywood toward United Western, enters the studio complex.",
      "relation": "Arrives at the complex looking for Sinatra.",
      "co_present": [],
      "activity": "On foot through the established streets between the two places.",
      "in_motion": true,
      "attested": "authored",
      "warrant": "The story requires Bowen to leave Martoni's and reach Sinatra at United Western; those loc_ and cast_ already exist. The night crossing is the faithful journey through that established world, not a new place or person.",
      "authored_from": ["loc_martonis", "loc_united_western", "cast_bowen", "cast_sinatra"],
      "evidence": ["loc_martonis", "loc_united_western", "cast_bowen", "cast_sinatra"]
    }
  ],
  "edges": []
}
```
