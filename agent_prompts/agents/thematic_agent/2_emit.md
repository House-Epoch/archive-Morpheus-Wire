## Failure modes

Do not:

- create `chr_` ids or event boundaries;
- reproduce dialogue text instead of citing `dlg_`;
- flatten `nar_`, `ke_`, `cfl_`, and `thm_` into one family;
- write a synopsis disguised as structure;
- invent conflicts or themes unsupported by the source;
- rank themes mechanically;
- prescribe shots, panels, pacing, blocking, movement, or video behavior;
- describe character arc change or audience knowledge;
- depend on any output from a later wave.

Before finishing, verify that every emitted id belongs to one of the four owned namespaces, every relationship between owned semantic objects resolves to an id emitted in this same call, every evidence reference is upstream, and no `chr_` appears anywhere in the output.

## A worked answer — `thematic_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "logline": "A harbourmaster who has kept an exact account of a debt for eleven years is finally in a position to call it in, and discovers that collecting is the one thing he cannot make himself do.",
  "time_span": "Six days in the present lane, against a single night twenty years back that the piece returns to three times.",
  "genre": "A chamber drama in a working port — procedural in its surface, moral in its argument.",
  "nodes": [
    {
      "cid": "nar_the_ledger",
      "tags": {
        "wave": "2.7",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "thematic_agent"
      },
      "title": "the ledger",
      "spine": "The book exists from the first page and is not opened until the last quarter. It starts as an object on a shelf that one man keeps and another man knows about, becomes a thing that can be set down on a counter as a threat, and ends as a thing set down and walked away from. The thread is not about whether the debt is paid — it is about what it costs to be the only person who has been keeping count.",
      "events": [
        [
          412,
          437
        ],
        [
          891,
          940
        ],
        [
          1204,
          1219
        ],
        [
          1655,
          1702
        ]
      ],
      "dialogue": [
        "dlg_0041",
        "dlg_0042",
        "dlg_0088"
      ],
      "principals": [
        "cast_ren",
        "cast_sett"
      ],
      "themes": [
        "thm_ledger_debt"
      ],
      "resolution": "resolved"
    },
    {
      "cid": "ke_ledger_refused",
      "tags": {
        "wave": "2.7",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "thematic_agent"
      },
      "extent": [
        412,
        437
      ],
      "dialogue": [
        "dlg_0041",
        "dlg_0042"
      ],
      "weight": "The hinge of the piece. Everything before it is Ren deciding to do this and everything after is him living with having not done it.",
      "narratives": [
        "nar_the_ledger"
      ],
      "why": "The offer is made and refused in nine rows without either man naming what is being offered. It is the only moment where both of them are in a position to end it and neither does, and the piece cannot be compressed past it without becoming a different piece.",
      "edges": [
        {
          "to": "nar_the_ledger",
          "type": "belongs_to"
        }
      ]
    },
    {
      "cid": "cfl_debt_called_in",
      "tags": {
        "wave": "2.7",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "thematic_agent"
      },
      "name": "the debt, and whether it is ever called",
      "between": [
        "cast_ren",
        "cast_sett"
      ],
      "kind": "interpersonal",
      "over": "prop_ledger",
      "stakes": {
        "cast_ren": "If he calls it he is the man who called it, in a place where that is the one thing a person is remembered for. If he does not, he has spent eleven years keeping a record for nothing, which is the reading he cannot survive.",
        "cast_sett": "The seat, which is held for life and lost for cause. A called debt is cause."
      },
      "escalations": [
        [
          412,
          437
        ],
        "dlg_0088",
        [
          1204,
          1219
        ],
        [
          1655,
          1702
        ]
      ],
      "resolution": "It ends without being called. Ren lifts his hand off the book and leaves it shut on the counter, and the piece is clear that this is a choice rather than a failure of nerve.",
      "edges": [
        {
          "to": "nar_the_ledger",
          "type": "belongs_to"
        }
      ]
    },
    {
      "cid": "thm_ledger_debt",
      "tags": {
        "wave": "2.7",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "thematic_agent"
      },
      "name": "keeping count is not the same as collecting",
      "statement": "The piece argues that an exact record is a kind of care and that acting on it is a kind of violence, and it refuses to say that either one is the honest thing. Ren's eleven years of accounts are the most attentive thing anyone in the story does for anyone else, and the moment he could act on them is the moment the attention turns into a weapon. The story does not resolve this. It ends with the book shut on the counter and both readings still live: that he spared the man, and that he wasted eleven years.",
      "showcases": [
        {
          "extent": [
            412,
            428
          ],
          "how": "States it. The book comes down on the counter and the hand stays on it — the record is present, exact and physically between them, and it is doing nothing except being present.",
          "carriers": [
            "cast_ren",
            "cast_sett",
            "prop_ledger",
            "dlg_0041"
          ],
          "narratives": [
            "nar_the_ledger"
          ]
        },
        {
          "extent": [
            429,
            437
          ],
          "how": "Tests it. Sett tells him to leave it there, which is the only moment anybody says out loud that the record could be acted on, and Ren does exactly that and it costs him the scene.",
          "carriers": [
            "cast_sett",
            "prop_ledger",
            "dlg_0042"
          ],
          "narratives": [
            "nar_the_ledger"
          ]
        },
        {
          "extent": [
            1655,
            1702
          ],
          "how": "Inverts it. Ren opens the book at last and finds his own hand has stopped being exact somewhere in the eighth year — the care he was so sure of was already gone, and he had been keeping the object rather than the count.",
          "carriers": [
            "cast_ren",
            "prop_ledger"
          ],
          "narratives": [
            "nar_the_ledger"
          ]
        }
      ],
      "evidence": [
        "r0412-r0437",
        "r0891-r0940",
        "r1655-r1702"
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
