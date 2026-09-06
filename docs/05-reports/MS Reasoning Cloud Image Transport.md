---
tags: [type/report, project/morpheus-wire, area/directing]
updated: 2026-09-06
---
# MS Reasoning Cloud Image Transport

The complete fourteen-image Brass Key visual-owner request completed with
`store:true` when its image inputs used signed HTTPS URLs for their original
immutable cloud objects. The full instruction, task JSON, source context and
all image bytes were preserved. Story Atom accepted the returned owner result;
this transport probe did not approve a Visual Bible or any story take.

The release now applies this transport to **new Grok 4.6 reasoning attempts**.
Owners, directors and observers share that paid reservation boundary. The
existing executor registry and its model, tariff and output limits are unchanged.
Other models require explicit transport policy; this canary proves Grok 4.6.

## Request and recovery contract

`pipeline/directing/cloud_images.py` records the exact owner, project, ordered
attachment manifests, original object paths, signed URLs and server-issued
expiry. Signing has no image transforms. Full cloud bytes and image hashes are
verified during prepared-input restoration. The proof independently fetched
all fourteen signed URLs and compared their complete bytes with those inputs.

The URLs are private bearer credentials within immutable request evidence;
they are never printed or included in request-object representations. Their
validity is bounded to 24 hours. A first POST requires at least 3,900 seconds
remaining and a full configured provider timeout plus a five-minute margin.
Expired unsubmitted inputs stop before the submission permit; their URLs are
never renewed in place. The request retains `store:true`, high-detail images,
disabled truncation and the complete source text.

Reservation first checks for an existing attempt. Its recorded transport is
authoritative, including historical data URIs. Replay checks the exact input,
model, tariff, paid bounds, usage and repair attribution without signing again.
Restoration and same-ID GET do not require unexpired image URLs. A submitted
request cannot become another POST through this change. The original failed
Brass Key request and unresolved hold remain unchanged; any Studio replacement
requires its separate explicit authorization and accounting.

The primary [xAI image-understanding documentation](https://docs.x.ai/developers/model-capabilities/images/understanding)
supports HTTPS image inputs and also warns about storing image requests. The
successful canary establishes this exact tested transport; it is not a provider
guarantee that arbitrary larger requests will always be storable.

## Actual proof

The source input is artifact `54e80e44-08f0-59c9-912b-b99db7a5fd26`, SHA-256
`3854403d74c8e6a6887727295c7f23e22bd83efc0272ffac29c5c9c884eb631a`.
Its fourteen original images total **9,851,293 bytes**. Only URL transport
changed the serialized provider payload from **13,580,485 to 456,273 bytes**.
The instruction SHA-256 stayed
`5873428752337071b3b92429eab933e8c4afd868740f0af9fa35427757bd6ed1`;
the task SHA-256 stayed
`ffd4a7339f1b2582b21efe79cb3586f31e91228e27d1343463e6fdefa8df1833`.

| Evidence | Exact identity |
| --- | --- |
| Canary run | `b71f133e-dc0d-4f48-b1e4-60719d14a8ee` |
| Canary attempt | `b22ff2d7-1de1-49bb-9bb5-a27f613d9f29` |
| Provider response | `d2694c52-b2a0-9722-ae34-ab18041be411` |
| Immutable control | `de42458e-987b-5947-ba25-40b8161ab7fd` |
| Request digest | `b13f55bb0e2233ad5fdca1b5e48c5f89e73980772eb69ab8e68441d685da7e36` |
| Streamed terminal artifact | `71dbb4b8-e4cb-53c9-bc41-5da4956b3150` |
| Streamed terminal SHA-256 | `090264aea140f8c1120ab925aef3cd4683ac3f21507750b78d4fcdd7ee078844` |
| Stored GET proof | `2b1e4394-3d82-5c19-8004-e86d5a181809` |
| Final cloud archive | `c0a7cca3-cf1b-5bdf-aa97-5328163cb8b9` |
| Final archive SHA-256 | `439bb6626f197fd3eccb39398d28fd76cdf87998ba2ccf6a0822655867039739` |

Exactly one POST produced `authoring_ready`, with **3,607,600,000 provider cost
ticks = $0.360760** and one durable attributed usage row. The conservative
reservation was $2.598304 under an explicitly authorized $3 ceiling. A fresh
process resumed by the cloud control; it recovered the settled response and
usage, and a new service instance repeated recovery with provider HTTP forbidden.

**Stored GET is faithful to the complete assistant message objects and usage,
but is not byte-identical to the streamed terminal envelope.** It omits the
streamed reasoning output item, supplies reasoning defaults, rounds floating
metadata and changes `completed_at`. Both complete response bodies remain in
Storage. The initial whole-output-array comparison correctly reported a mismatch;
the subsequent audit explicitly verified entire assistant message objects and
the complete usage object without filtering their contents. No production
validator or stored-response integrity rule was weakened.

This is an **operator-funded transport and usage proof**, using real Supabase
Storage and retained hosted schema
`ms_frame_probe_9baf59740f9a4bce865d10966b90592c`. It is not a public-wallet or
Studio replacement proof. Its budget, attempt, usage and immutable archive remain
available for cold recovery and accounting review; do not drop the schema while
that review is outstanding. The aggregate operator exposure after this charge is
$12.649950 historically, or $12.643370 after the separately applied $0.006580
provider-cost correction. No historical ledger row was rewritten.

The cloud control is authoritative. Local central reports are convenience copies:
`20260906-045313_full-owner-url-canary.json` (complete-input comparison),
`20260906-045857_full-owner-url-get-audit.json` (provider differences), and
`20260906-050031_full-owner-url-canary.json` (successful stored GET and recovery).

## Validation scope

The combined focused suite passed **100 tests** in 54.07 seconds under the
isolated upgraded dependency environment; changed Python files passed Ruff.
JUnit evidence is `20260906-ms-reasoning-url-default.xml` in the central project logs.

Focused tests cover fourteen exact ordered images through the real HTTP adapter
with intercepted provider I/O; no context loss; original-object path and owner
binding; expiry before a submission permit; same-ID GET after expiry; no URL
renewal; historical data-URI restoration; new-attempt default selection; and
replay rejection for changed prices, limits, usage, input or explicit policy.
Those tests are separate from the actual paid proof above. Generated-video
quality, full clip/audio review and public Studio replacement acceptance remain
their own evidence requirements.
