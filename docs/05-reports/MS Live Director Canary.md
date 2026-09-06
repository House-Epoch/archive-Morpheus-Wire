# MS Live Director Canary — 2026-09-05

**Unsuccessful; no real-provider direction or retrieval proof.** Three distinct
POSTs were made in the isolated fixture project `ms-test-57d6bb81e5a34842`.
Each had one durable attempt and a conservative 2,598,304 micro-USD reservation.
Their aggregate ceiling was raised explicitly from $3 to $6 to $9 while keeping
the earlier unresolved holds. The aggregate remaining hold is 7,794,912 micro-USD.
This is reserved capacity, not a measured charge. No image renderer was enabled.

| Attempt | Outcome | Retained SQL schema |
|---|---|---|
| `629b898f-c651-4201-a142-f7a74beda975` | Non-200; the original transport discarded status/body. Provider identity and actual cost unresolved. | `ms_frame_probe_0b257be847f748fcacc51af080dc163e` |
| `dd4b4f3d-791e-4d74-8503-6f137d3b0a68` | HTTP 400, `invalid_image`: 16×12 is below the provider's 512-pixel minimum. Full redacted diagnostic preserved. | `ms_frame_probe_16268356c0b84fc3b7ed03b8e7adb630` |
| `7e167ecb-45b5-4edb-baa7-c8943f466f8c` | Corrected 32×24 fixture; 180-second timeout before a response ID. No replacement call submitted. | `ms_frame_probe_4cfe3114c0d3495ea1b3283df2c9039f` |

[MS Live Director Canary Evidence.json](MS%20Live%20Director%20Canary%20Evidence.json)
contains the cloud control, input, diagnostic and archived SQL references. The
live SQL remains authoritative for unresolved attempts. Do not erase or reset
them, fabricate zero cost, or replay a POST to recover a missing response ID.
Fresh independent processes subsequently reopened all three as
`operator_reconciliation` with HTTP disabled, preserving the exact aggregate
hold. That check is included as `reconciliation_replay` in the evidence JSON.
Two additional setup runs failed before submission (an incomplete BudgetPlan
fixture and an isolated asset-index mirroring omission); their cloud archives
remain available. They did not make model calls.

## Changes driven by real evidence

The transport now retains bounded failed-response bodies privately and exposes
only a redacted status in errors. It rejects undersized or unsupported xAI image
inputs before reservation. The cloud recovery suite includes a persisted HTTP
rejection with unchanged hold and no second POST. Corrected synthetic fixtures
use 768 pixels; original immutable inputs were preserved.

The synchronous response body can arrive after the caller's timeout, leaving no
durable provider ID. New requests now retain a response ID as soon as the
stream exposes it, before waiting for full output. xAI documents Responses
streaming and recommends longer timeouts for reasoning models, but that alone
does not prove early ID delivery or retrieval after disconnect. Those behaviors
pass intercepted-HTTP and hosted recovery tests, but still need a separately
bounded successful real-provider canary. No further paid POST was made for the
streaming implementation.
[Streaming](https://docs.x.ai/developers/tools/streaming-and-sync),
[stored responses and reasoning timeouts](https://docs.x.ai/developers/model-capabilities/text/generate-text).

Read-only API-key validation returned HTTP 200, unrestricted endpoint/model ACLs,
and false values for team/key blocked and key disabled. The production env block
and original checkout use the same inference key. No xAI management key or team
ID is configured in those inspected settings. The original `.env`, `.env.local`
and Railway production web/worker variables were rechecked after the owner's
env-location reply: only the inference key is present. That key returned 401
from the management-key validation endpoint. Thus this report cannot reconcile
unknown usage through the management billing API. No credentials are included.

The model route was rechecked against the authenticated `grok-4.6` metadata.
The bound used its 500,000-token context, the higher $4/$12 per-million rates,
8,192 output tokens and a $0.50 additional allowance. Context and price-unit
sources are pinned in the cloud capability record.
[Grok 4.6](https://docs.x.ai/developers/grok-4-6),
[pricing](https://docs.x.ai/developers/pricing).

The intended test was refusal of deliberately incomplete synthetic context,
followed by repeated retrieval and fresh-process cloud recovery. It never
reached those acceptance assertions. No browser, full-frame quality, wallet
debit or deployment proof is inferred from this canary.
