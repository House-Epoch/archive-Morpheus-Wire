
> Historical evidence recorded before the audience-context migration. Viewer behavior below is retired and does not define current execution; see [[Audience Context]].

# Orchid Viewer replacement readiness

## Live state

The same Orchid project remains stopped at legacy Viewer attempt 76. A fresh
production read found zero active jobs, zero new semantic submissions, unchanged
checkpoint `0423c3f14e16a18826ffe48ee322b04509d250a480a42b4216e882c84e2989af`,
wallet 8,018 and project credit net 0. The original job remains terminal with
`semantic_outcome_unknown`, no retrieval identity and unknown cost.

The chosen 24-hour cooling period has not elapsed. The conservative boundary
is September 13, 2026 at 19:28:17.202519 UTC, or 12:28 p.m. Phoenix. No deadline
automatically authorizes spending. No paid replacement was submitted.

## Compact whole-chronology contract

[Story Atom #131](https://github.com/House-Epoch/story-atom/pull/131) implements
shared exact semantic strings and explicit ordered state edits. It preserves
one whole-chronology call and expands the canonical Viewer arrays mechanically.
It does not infer audience knowledge, paraphrase paid text, or introduce fan-out.

Two complete historical 24-event responses were losslessly encoded and measured
using xAI's `grok-4.3` tokenizer endpoint. No completion request was made for this
measurement.

| Historical response SHA-256 | Original tokens | Compact tokens | Scaled to 484 events |
| --- | ---: | ---: | ---: |
| `f9946b0479d394a94dbcb5218c9056b187eaffdcbc3d9209eecb503d91d6da57` | 9,159 | 2,079 | 41,926 |
| `f0794ac8f99a508884eccf7513ce4ed83cea0840c10bbda4be19cdaae0aef398` | 21,618 | 3,772 | 76,069 |

The high estimate uses 72.5% of the 104,857-token safety threshold and 58.0% of
the 131,072-token provider ceiling. This is sample extrapolation, not actual
full-response capacity proof. The decoder's byte limit is not a token guarantee.

A provider-free preflight from the exact downloaded cloud checkpoint verified:

- All 76 historical paid-call rows unchanged.
- Exact 484-event order unchanged; order hash `38ef209c5723b8954cc3ddec9b3e213d2faa8595883191162801711c9afa5251`.
- Accepted Chrono publication and Arc artifacts still valid.
- Viewer shared semantic prefix unchanged: `c48b0d74ff3f75c6319c6feeaf55c41cfee09147c605e6ce5d94ef8406a78d99`.
- Viewer request identity changes with the emit contract and must be recomputed
  against the final published pin before approval.

## Remaining gates

The SDK exception is disabled without a host resolver. It checks explicit
authorization, 24-hour cooling, original paid-row hash, unchanged source and
replacement request, and measured compact capacity binding. It creates only one
separate intent and preserves historical rows on acceptance.

This is not yet a deployed operational replacement path. The Morpheus cloud
authorization operation must still be implemented and verified to reserve and
consume the grant atomically with the durable submission journal, bind current
checkpoint/source/Chrono/Arc/build evidence, enforce exclusive dispatch, and
recover the same intent after scratch deletion. Then the published pin and full
backend/SQL/package CI must pass before matching web and worker deployment.

Only after those gates, cooling and explicit one-replacement authorization may
Viewer submit through the deferred transport. Dialogue and Chrono remain reused.
The old Viewer outcome and cost stay unknown; acceptance must not rewrite them
as failure or zero cost. Downstream authoring, generation package, references and
Director v2 media are not yet reached.
