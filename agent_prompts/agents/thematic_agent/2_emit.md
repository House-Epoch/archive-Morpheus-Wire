## What you emit

Agent: `thematic_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`nar_`, `ke_`, `cfl_`, `thm_` only -- named slugs. Never mint `chr_`, `spk_`, or collapse the four families into one. Cross-links between families use ids minted in this same call.

## Field contract

### `nar_` thread

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `nar_<slug>` |
| `title` | yes | short thread name |
| `spine` | yes | causal/attention line through the piece -- citation-heavy, not a synopsis |
| `events[]` | cond | source coordinate ranges the thread occupies; empty on graph-authored threads |
| `dialogue[]` | yes | supporting `spk_` ids; empty when none exist yet |
| `principals[]` | yes | primary `cast_` / related ids |
| `themes[]` | yes | related `thm_` ids |
| `resolution` | yes | open / resolved / suspended (story state) |
| `warrant` / `authored_from` | graph | graph-authored threads only -- omit forged coordinates |

### `ke_` key turn

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `ke_<slug>` |
| `extent` | cond | precise coordinate range when source-backed; omit on graph-authored |
| `dialogue[]` | yes | load-bearing `spk_` ids; empty when none exist yet |
| `weight` | yes | why the piece cannot lose this moment |
| `narratives[]` | yes | `nar_` ids it belongs to |
| `why` | yes | why it is indispensable (not an event-boundary order) |
| `warrant` / `authored_from` | graph | graph-authored turns only -- omit forged `extent` |
| `edges[]` | no | `belongs_to` related `nar_` |

### `cfl_` conflict

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cfl_<slug>` |
| `name` | yes | conflict handle |
| `between[]` | yes | opposing parties (`cast_` / institutional ids) |
| `kind` | yes | interpersonal · internal · institutional · environmental · circumstantial |
| `over` | no | contested object / stake locus (`prop_`, etc.) |
| `stakes` | yes | per-side map of what is at risk |
| `escalations[]` | cond | coordinate ranges and/or `spk_` ids when attested; empty on graph-authored |
| `resolution` | yes | how it ends (or that it does not) |
| `warrant` / `authored_from` | graph | graph-authored conflicts only |
| `edges[]` | no | `belongs_to` related `nar_` |

### `thm_` theme

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `thm_<slug>` |
| `name` | yes | claim in this story's terms |
| `statement` | yes | what the piece argues -- not a generic label |
| `showcases[]` | yes | `{extent, how, carriers[], narratives[]}` -- how it is shown/tested/inverted |
| `evidence[]` | cond | coordinate ranges when attested; empty on graph-authored arguments |
| `warrant` / `authored_from` | graph | graph-authored themes only |

Envelope is `nodes` / `edges` / `has_more` only -- no top-level synopsis keys.

## Fail conditions
- Creating `chr_` or event boundaries; flattening families
- Reproducing dialogue text instead of citing `spk_`
- Inventing conflicts/themes with neither source support nor an honest warrant; ranking themes
- Prescribing shots, panels, blocking, movement, arcs, or audience knowledge
- Top-level keys outside the mandated envelope
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `thematic_agent`

```json
{
  "nodes": [
    {
      "cid": "nar_the_ledger",
      "tags": {"wave": "2.7", "kind": "interpret", "scope": "full-feature", "authored_by": "thematic_agent"},
      "title": "the ledger",
      "spine": "The book starts as an object one man keeps, becomes a threat on a counter, and ends shut and walked away from. The thread is what it costs to be the only person keeping count.",
      "events": [[412, 437], [891, 940], [1204, 1219], [1655, 1702]],
      "dialogue": ["spk_dlg_0041_0001", "spk_dlg_0042_0001", "spk_dlg_0088_0001"],
      "principals": ["cast_ren", "cast_sett"],
      "themes": ["thm_ledger_debt"],
      "resolution": "resolved"
    },
    {
      "cid": "ke_ledger_refused",
      "tags": {"wave": "2.7", "kind": "interpret", "scope": "full-feature", "authored_by": "thematic_agent"},
      "extent": [412, 437],
      "dialogue": ["spk_dlg_0041_0001", "spk_dlg_0042_0001"],
      "weight": "Hinge of the piece: everything before is deciding to call the debt; everything after is living with not calling it.",
      "narratives": ["nar_the_ledger"],
      "why": "Offer and refusal land in nine rows without naming what is offered; compress past this and the piece becomes different.",
      "edges": [{"to": "nar_the_ledger", "type": "belongs_to"}]
    },
    {
      "cid": "cfl_debt_called_in",
      "tags": {"wave": "2.7", "kind": "interpret", "scope": "full-feature", "authored_by": "thematic_agent"},
      "name": "the debt, and whether it is ever called",
      "between": ["cast_ren", "cast_sett"],
      "kind": "interpersonal",
      "over": "prop_ledger",
      "stakes": {
        "cast_ren": "Calling it makes him the man who called it; not calling wastes eleven years of record.",
        "cast_sett": "The seat, held for life and lost for cause."
      },
      "escalations": [[412, 437], "spk_dlg_0088_0001", [1204, 1219], [1655, 1702]],
      "resolution": "Ends without being called. Ren leaves the book shut on the counter.",
      "edges": [{"to": "nar_the_ledger", "type": "belongs_to"}]
    },
    {
      "cid": "thm_ledger_debt",
      "tags": {"wave": "2.7", "kind": "interpret", "scope": "full-feature", "authored_by": "thematic_agent"},
      "name": "keeping count is not the same as collecting",
      "statement": "An exact record is a kind of care; acting on it is a kind of violence. The story refuses to pick which is honest.",
      "showcases": [
        {
          "extent": [412, 428],
          "how": "States it -- book on the counter, hand on it, doing nothing but being present.",
          "carriers": ["cast_ren", "cast_sett", "prop_ledger", "spk_dlg_0041_0001"],
          "narratives": ["nar_the_ledger"]
        },
        {
          "extent": [429, 437],
          "how": "Tests it -- Sett says leave it; Ren does, and it costs him the scene.",
          "carriers": ["cast_sett", "prop_ledger", "spk_dlg_0042_0001"],
          "narratives": ["nar_the_ledger"]
        },
        {
          "extent": [1655, 1702],
          "how": "Inverts it -- Ren finds his hand stopped being exact in the eighth year.",
          "carriers": ["cast_ren", "prop_ledger"],
          "narratives": ["nar_the_ledger"]
        }
      ],
      "evidence": ["r0412-r0437", "r0891-r0940", "r1655-r1702"]
    },
    {
      "cid": "ke_ren_chooses_the_cost",
      "tags": {
        "wave": "2.7",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "thematic_agent",
        "attested": "required",
        "freedom": "balanced"
      },
      "dialogue": [],
      "weight": "The source stages the refusal; the choice that makes the refusal costly is the turn the architecture still needs.",
      "narratives": ["nar_the_ledger"],
      "why": "Without this turn, cfl_debt_called_in never changes cost and nar_the_ledger stays a still life of a book on a counter.",
      "authored_from": ["nar_the_ledger", "cfl_debt_called_in"],
      "warrant": "The conflict already minted as cfl_debt_called_in requires a choice that raises the cost of not calling the debt; the source never stages that choice.",
      "edges": [{"to": "nar_the_ledger", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```