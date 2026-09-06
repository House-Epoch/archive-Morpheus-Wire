---
tags: [type/contract, project/morpheus-wire, area/media]
updated: 2026-09-06
---
# MS Machine AV Affordability

Automatic video production must fund its complete audiovisual inspection before
buying a new clip direction or render. Migration
`20260907051000_ms_machine_av_affordability.sql` and the pure service
`pipeline/production/machine_av_affordability.py` provide this obligation inside
the **same approved production budget**. This note describes the isolated
implementation and offline validation; it does not claim deployment, a paid
machine observation, or automatic acceptance of production media.

## Exact obligation

An owned `automatic_clear` run gets one immutable group for the resolved
director/media/revision pair. Its ID is UUID5 of the media attempt ID and
`ms.machine_av_commitment/v1:` followed by the director ID. Two allocation rows
bind the exact future observer IDs, repair/purpose partitions and frozen tariffs:

| New machine profile | Reserved maximum | Agent slots |
| --- | ---: | ---: |
| `gemini31_machine_av_24fps_three_sources_v1` | 5,800,000 micro-USD | 1 |
| `whisper_machine_current_pcm_120s_v1` | 200,000 micro-USD | 1 |

These bounds use the existing captured primary evidence in
[ms-full-av-primary-evidence.json](ms-full-av-primary-evidence.json), whose
canonical evidence digest is
`dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8`.
They preserve the researched Gemini token tiers and Whisper L40S compute rate,
including the explicit additional fee maxima. They do not rename or reinterpret
any historical operator observation request.

The budget row lock serializes allocation with every ordinary reservation.
Earmarks occupy held money, the normal partition when applicable, two agent
slots, and applicable run-wide repair/replan counts. The initial check also
requires the new director's frozen maximum and call slot. New authored clip
director/media reservations and first submissions require the matching complete
funded pair. Ordinary media, duration, total-dollar and per-target caps remain
in force. No child budget, wallet debit, fake attempt or usage event is created
by allocating the pair.

Whisper observes only the current clip's full PCM first. Reserving Gemini, and
both its dedicated and generic first-submission paths, require the group's exact
completed Whisper attempt, output, receipt and settled usage record. A slot is
redeemed by subtracting its earmark and creating the real observation attempt in
one transaction. The money/count total is unchanged; any failure rolls back
both operations. Actual named provider quantities settle with their frozen
rates and original usage attribution. Unsupported independent billing evidence
retains reconciliation responsibility; no invoice or zero charge is invented.

## Complete source and recovery

Before the first observation reservation, a canonical, hash-bound cloud archive
must authenticate the actual delivered media attempt, settled wallet, clean
media contract and exact current candidate. It retains the complete prepared
director input, full direction, compiled request and paid director request.
The latter's original bytes must match the settled director attempt's input
manifest and bind the same prepared input. Original receipt and contract
diagnostic references are also mandatory.

The archive partitions every original attached image in order. A still can be
represented by a full predecessor/rejected video only when its original role is
sample-only and exact source, sample and decoded-pixel evidence agree. Accepted
predecessors must match the immediately preceding accepted lane slot. Rejected
sources bind the exact owner review or machine repair verdict and candidate
bytes. The current clip's blind PCM scope cannot become a combined or prior
audio scope. No source word, reference or audio track is silently removed.

The archive is limited to 4 MB without truncation; full media and large original
compiled bytes remain separately hashed cloud artifacts. Bounds of 32 original
image references, 10 remaining stills, three full videos, 24 requested FPS and
45 seconds combined are checked separately from money. SQL verifies durable
identities and supplied proof structure. The companion media implementation
must perform the actual full decode, pixel/PTS comparison and PCM derivation;
SQL does not decode files or assess creative quality.

Once a slot records the exact validated archive, cold replay uses that immutable
archive and its copied artifacts instead of mutable historical source rows.
The other slot and a canceled slot's successor cannot substitute a different
archive. Completed or uncertain requests keep their original identities and
accounting; an exact replay does not buy another observation.

Owner Stop preserves earmarks for unknown director work, submitted media and
submitted observations. Untouched future observation earmarks can be released
when media is absent or provably canceled before POST, with neither observer
submitted. A completed director's paid facts remain unchanged. Resuming future
work must reacquire funding in the original budget. Canceled observer requests
append independently derived slot generations, preserving a completed transcript.
If Stop canceled a director before any media request existed, a pair-derived
successor group preserves the earlier group and requires the exact original
Stop lineage. Unknown submissions cannot acquire replacement identities through
this path.

## Integration and evidence

The worker consumes `ensure_machine_av_affordability(...)` before new clip
spending and uses the returned group ID for archive, request and report binding.
Its reserve/begin/settle adapters call the dedicated machine AV RPCs. The group
is spend authority, not take acceptance; a separately validated machine verdict
owns acceptance. Existing Grok observation and operator AV paths remain distinct.
This funding obligation covers the current take's mandatory pair, not every
future clip or discretionary repair. Capacity failures must stop new spending
with the existing fixed affordability explanation.

`tests/postgres/machine-av-affordability.test.mjs` passed **75 actual PostgreSQL
checks** on PGlite, composing the installed budget/Stop/usage/043 functions,
frozen 045 policy and 050 multi-video migrations with 051. It covers atomic
rollback, exact replay, owner/fence/partition caps, sample/source misbinding,
current/prior/rejected associations, independent settlement, repeated Stop
generations, missing-proof NULL guards and unchanged legacy function bodies/security modes/ACLs. Synthetic
prior media goes through real reservation and settlement RPCs before the clean
acceptance trigger permits its fixture row. Rejected authority rows and media
bytes remain explicit fixtures. This is a single engine, not hosted concurrent
workers, a real-wallet debit, or a provider media-inspection proof.

The two Python affordability suites passed **37 checks**; Ruff passed. Python
tests verify exact frozen-route/group bindings using RPC doubles, with financial
behavior tested separately on PostgreSQL. No live UI, database, provider or
financial mutation was performed for this change.

Related: [[MS Observer Affordability]] · [[MS Paid Director]] ·
[[MS Paid Media and Output]] · [[Reliability Contract]].
