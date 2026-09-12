---
tags: [type/report, project/morpheus-wire, story-atom, recovery]
updated: 2026-09-12
---
# Orchid canonical source recovery proof

The existing Orchid project was reconciled atomically and restored on a
replacement production worker without purchasing semantic work. Chrono attempt
three was started only after every source, history, receipt and capacity gate
passed. The provider returned a complete chronology, but persistence retained 83
nodes from attempt two and failed the effective-graph ownership gate. The run is
stopped; no accepted authored revision or downstream media is claimed.

Project: `orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a`.

## Releases

The preventive release, Morpheus #771, passed all four CI jobs on exact head
`7ca7d4507666dc822b314dc01b6b4748490d0076`: 4,689 backend tests, five skips, one
deselection, ten frozen package/Studio checks, frontend, Playwright, SQL and
dependency audit. It merged as `c3cbfd02c3c49dd3cb155d7136679d0f8694aaff`.
Both deployed services and their Story Atom pin were verified. Live probe
`34703273387` passed with gateway p95 70–341 ms, zero stalls and three signed-in
browser checks.

A signed-in browser tested the deployed wizard's outgoing request with all
creation/upload/generation writes intercepted. It sent one upload and a pitch
containing only “Adapt the uploaded story faithfully.” No manuscript text was
copied into the pitch and no real project or paid job was created. The deployed
worker's read-only preflight separately refused unreconciled Orchid because
`pitch.md` still owned source rows; it made no provider calls or cloud writes.

The separate recovery operator, #772, passed all four CI jobs on exact head
`00e394be08fe95854096711c97c2fefdd03764ab`: 4,697 backend tests, five skips, one
deselection and ten package/Studio checks. It merged as
`52c5a6883aba00cb5ed75ee385c24dc575dcd032`. Web and worker both serve that commit
with Story Atom actual and pinned equal to
`6a9c9d2ad162a2c8fcbead985dd1cd0894fed90a`. Live probe `34704030287` passed.

## Atomic publication and replacement worker

The additive seven-pointer migration was applied before release. Execution is
denied to `anon` and `authenticated`, and allowed to `service_role`. Its Git
migration version `20260912151820` was recorded applied after MCP installation.

Receipt `5b559b0a-8011-4e49-8bd1-cb7b9e9ab346` was committed at
`2026-09-12T16:07:18.513991Z`, atomically replacing Store, graph, intake manifest,
grid JSON/text, source index and onboarding configuration. Five unchanged source
inputs were fenced with the old pointer set. Original raw source and paid
responses remain preserved.

Publication ran on worker deployment `f0788a03-5dc4-47ff-b8ff-3fbb9fdf87e3`.
Its applied scratch was discarded before cloud restoration. With zero active
pipeline jobs, the worker was then replaced by deployment
`c6fdbec1-55d8-4d51-bfc2-b5e03ed4897f` at the same commit. That replacement
downloaded the current cloud artifacts, verified their checksums and the
receipt, and inspected the Store through the published SDK. A repeated apply
returned `verified_existing` without applying edits again. Post-replacement
live probe `34704328013` also passed.

| Cold-restored gate | Result |
|---|---:|
| Dialogue records | 613 |
| Canonical Dialogue field records preserved | 603 |
| Retained, remapped Min Zhu clauses | 10 |
| Active speech units | 406 |
| Orphan speech units | 0 |
| Derived-source speech units | 0 |
| Canonical source documents | 1 |
| Historical paid-call rows unchanged | 73 |
| New Dialogue/provider usage rows during reconciliation | 0 |
| Customer project credits before / after reconciliation | 0 / 0 |
| Wallet before / after reconciliation | 8,018 / 8,018 |
| Active holds after reconciliation | 0 |
| Estimated complete Chrono output tokens | 60,067 |
| Safety allowance / provider ceiling | 102,400 / 128,000 |

The historical call-row digest is
`592007bed0c7bf46af210dcfa489ab61e9d6e7b6ec200a6773e3f08e7192a1e9`.
The 603 canonical Dialogue field-record digest is
`2b4902c5dc841c190e7d8ceaa4714829b5de0ae654f1e2a45a2f736681f8fb63`.
Both match before publication and after replacement-worker restoration.

The source-authority proof is cloud artifact
`c996de47-103c-572e-86a0-937b658c6515`, SHA256
`55fc6b35469b2bb67b9e4ebb11fc6cc76964fbcfd351036bb98dd164b7ad90f2`.
The replacement-worker verification is cloud artifact
`94417711-1c7d-5b95-b527-526c4a55b539`, SHA256
`f32b44fe6fa9fe98aefd33764713e084cd51d9c7a9009dd7b74b92eaabee4801`.
Both are immutable manifests in the project's `orchid-source-authority-<receipt>`
Storage namespace. The published reconciled Store SHA256 is
`88724a115b94bdf7ce9fd78ebe003eef0750886f504998bda2021a7918609632`.

## Bounded Chrono attempt three

The ordinary authenticated outline retry was requested at
`2026-09-12T16:11:31.781620Z`, correlation
`1711e856339a427691ea409d6010023a`. The worker hydrated the project from cloud
before spawning phase one. The verified recovery frontier is
`3 → 3.2 → 3.4 → 3.5`, excluding Dialogue.

The first live observation records call 74, `chrono_agent`, attempt count 1,
run `01a09663-ba9c-7135-8fcc-907db32ab171`, 406 active speech units, zero new
Dialogue submissions and unchanged first 73 call rows. The monitor stops the
project on any Dialogue submission, additional Chrono attempt, or historical
call-row mutation. This is a complete replacement, not continuation or
acceptance of attempt two's chronology.

The job stopped at `2026-09-12T16:20:37.746012Z`, with no automatic additional
purchase. Its raw response and effective persisted graph differ:

| Measurement | Paid response | Persisted graph |
|---|---:|---:|
| Expected active speech units | 406 | 406 |
| Speech-bearing chronology nodes | 406 | 464 |
| Speech units placed exactly once | 406 | 348 |
| Missing speech units | 0 | 0 |
| Multiply claimed speech units | 0 | 58 |
| Malformed speech-bearing nodes | 0 | 0 |
| Unknown speech claims | 0 | 0 |
| Total chronology nodes | 484 | 567 |

The 83 extra current nodes are exactly `chr_0485` through `chr_0567`. Every
one retains attempt two's run `01a095f0-5cb9-7368-bea7-eaadda9324d6` and fields
byte-for-byte. Of these, 58 claim active speech units already owned by the new
response. Thus the 58 blocking problems are explained by the retained old tail,
not missing or duplicated speech in the paid answer. The runtime writes nodes
by identity but does not retire absent prior chronology nodes; its persisted
ownership validator correctly prevents acceptance of the resulting union.

The actual attempt-three prompt includes all 406 active speech IDs and zero
retired speech IDs. The prompt artifact observed while the call was pending
was still attempt two's file; the completed cloud artifact has the new hash
below. That pending file is not evidence of a stale provider request.

One Chrono purchase returned valid JSON with finish reason `stop`, 149,071 input
tokens and **45,024 output tokens**: 35.175% of the 128,000 ceiling and 74.956%
of the 60,067 estimate. Output capacity did not cause this failure. Dialogue
submissions remained **zero**, and all first 73 authoring-call rows retain the
original digest above.

Usage row `70e30948-28a7-487b-8c69-10411b94ad02` records the canonical rate-card
estimate **$1.496764**. Provider-reported actual cost is **unavailable**, not
zero. Story Atom's separate cost calculation reports $1.645832 and includes a
cache-write premium; neither number is an invoice. Usage job
`5c0a70c6-6b41-44c5-8e5c-965fd1495c30` is failed with
`cost_class=platform_loss`. Customer project credits remain **0 → 0**, wallet
**8,018 → 8,018**, with no holds or credit transactions.

The failed cloud checkpoint is artifact `cea1a51c-982d-4f10-95c9-1a77eb17e721`,
SHA256 `c0959485d77c5a8401c794082ab755e4dad080811d9ef31df2923aef82236396`.
Preserved response artifact `bf2cf766-3ba8-4149-a88a-bd4ba6eb6040` has SHA256
`9f004789cc9fd8516dab9c08c113e54f82fdcb4475123c92ec22417db786831a`.
Prompt artifact `e9b0bf70-36c4-4aa7-a75b-525106e59643` has SHA256
`51570cc93a448b7be28069888494f3d74b17578adaf110aaa5b336b930d792a9`.

Chrono attempt four is not authorized by this recovery gate. The next repair
must reconcile the already-paid complete replacement with the current Store,
preserve historical versions and paid evidence, validate the effective graph,
and establish an accepted artifact without a provider submission. The current
runtime has no supported operation that performs that entire transition; simply
deleting nodes or marking the failed call complete would bypass its contract.
No production mutation of that kind was performed. Downstream authoring,
generation-package handoff, references and explicit Director v2 proof remain
blocked on that repair.
