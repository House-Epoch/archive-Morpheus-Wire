---
tags: [type/contract, project/morpheus-wire, area/media]
updated: 2026-09-06
---
# MS Observer Affordability

The production lane earmarks its mandatory Grok observation before buying a
new direction or render. Previously, a render could consume the remaining
money or last agent call and leave no capacity to inspect its result.
Migration `20260907043000_ms_observer_affordability.sql` and
`pipeline/production/observer_affordability.py` implement this boundary.
This note describes the reviewed implementation; it is not a hosted migration
or paid production verification claim.

## Allocation and redemption

The worker derives the observer maximum from the exact frozen reasoning route:
the whole input context window, maximum output tokens, every price meter and
the explicit fee allowance. SQL recomputes that tariff's integer bound. It
checks owner, authored unaccepted slot, current run revision, active job and
live execution fence before changing the budget.

Under the existing budget row lock, one durable observer commitment adds that
maximum to held micro-USD and reserves one agent-call slot. Normal spending
also occupies the normal partition, preserving the approved repair allowance.
The pre-direction check includes the additional director maximum and call;
director and observer repair/purpose flags are recorded separately. A held
repair/replan commitment counts toward the existing run-wide purpose cap.

The commitment is not a provider attempt, usage event, wallet debit or outbox
dispatch. It identifies the exact future observer and linked director/render
IDs. The actual observer request is created only after its complete media input
exists. Its normal reservation wrapper releases the allocation and reserves
the real request in one transaction. The net hold and call count do not grow;
any identity, usage or reserve failure rolls both changes back. Exact replay
returns the original record without charging or reserving again.

New director/media attempts for registered authored slots, including an old
reserved attempt's first submission, require the matching held commitment.
The ordinary run/call/media limits still apply. Standalone operator canaries
without authored lanes retain their existing authorization path.

## Stop and recovery

Submitted, uncertain and completed paid attempts retain their original requests
and recovery path. Reading their saved outputs does not require a new observer
allocation or a current affordable new-work route. Historical observer
reservations still replay through the original reservation implementation.

Owner Stop first runs the installed cancellation transaction. A future observer
allocation is released if its render is absent or was canceled before
submission; resuming that unsubmitted render reacquires funding under its new
immutable ID. If the render crossed the submission boundary, the still-held
observer allocation remains reserved. If the real observer was already
reserved and owner Stop cancels it, the original cancellation semantics apply;
the allocation record is marked canceled without refunding twice. No original
attempt, request, receipt, usage attribution or wallet history is rewritten.

Insufficient funds/call/purpose allowance produces fixed owner-facing advice
before another paid call. Exact allowlisted codes enter the structured worker
outcome; raw database text remains private. Replaying an allocation after a lost
reply does not consume additional money or calls.

## Boundaries and validation

This protects one mandatory Grok observation for a newly purchased take. It
does not promise enough money for every future frame, clip or discretionary
retake. Human review itself adds no provider call. An automatic policy that
requires complete Gemini/Whisper audiovisual inspection adds a separate
financial obligation; its exact audit tariff and two agent slots must also be
reserved before purchasing the clip. This one-call allocation does not fund
that additional audit.

Image count/byte capacity and renderer prompt limits remain independent gates.
No prompt, source fact, visual input, schema, generated output or existing paid
payload is trimmed or changed to fit this budget check.

`tests/postgres/observer-affordability.test.mjs` executes the actual installed
budget, Stop, immutable usage, purpose-cap and new allocation migrations with
synthetic rows on PGlite. Its 45 checks cover rollback, lost-reply replay,
mixed repair partitions, Stop around actual submission permits, historical
recovery, direct-reservation refusal and service-only private cores. This is a
single PostgreSQL engine, not a hosted concurrent-worker or real-wallet proof.
The Python tests exercise the real frozen-route helper and runtime call sites
with cloud/provider test doubles. Existing recovery tests rehydrate complete
inputs from synthetic Storage and decode real FFmpeg samples before publishing
their synthetic review. No provider, production database or live UI action was
performed for this change.

The focused release check passed 219 Python tests plus the vault wikilink
check. The composed PostgreSQL command passed 98 checks: 45 new allocation
cases plus the existing creation-usage and run-wide purpose-cap suites.

Related: [[MS Paid Director]] · [[MS Paid Media and Output]] ·
[[MS Worker Outcomes]] · [[Reliability Contract]].

## Autonomous full AV allocation (2026-09-07)

Migration `20260907063000_ms_full_av_commitment.sql` now earmarks the production
Gemini AV profile's $5.80 maximum and one additional agent call alongside the
regular observer commitment, before new automatic video direction. It checks
both the total and normal partitions, including the prospective director call.
A trigger enforces the earmark before video reservation or first submission.
The exact source-bound AV reservation atomically redeems it; Stop releases it
only while the video is provably unsubmitted. Existing paid artifacts remain
recoverable, and historical separate AV reservations are not retroactively moved.
For current `automatic_clear` clips this remains a conservative pre-submit
money-safety allocation, not a required observer dispatch. Direct clip acceptance
releases the untouched regular-observer and full-AV holds atomically. Historical
machine-reviewed clips may still redeem the configured full video/audio Gemini
examination; a future policy adding Whisper must reserve its additional obligation.
