# Governing scope update — 2026-09-19

This records the user's latest decisions and supersedes conflicting Suno/music-generation and immediate Stripe-credential requirements in the supplied handoff. It is implementation scope, not a claim that the editor or billing is complete.

## Audio

No Suno adapter, API credential, music-generation operation, provider probe, cost estimate, or launch dependency. No substitute music-generation service is implied. Owner confirmed 2026-09-20: Suno is out because there is no API support; it is not a planned later feature.

Users import actual audio files into private storage and place them on production audio tracks. Preserve original bytes and an immutable Artifact revision. Placements belong to a production and retain exact source trim boundaries, timeline start, gain, mute, and fades in the shared 24,000-tick timebase. Multiple placements may reuse a source without changing it.

Required editing: add/remove tracks and placements, move, trim, split, adjust volume, mute/solo, fades, waveform/transport synchronization, undo/history, and mix audio into exports. Keep native video audio, optional unlinking/extraction, and truthful labeling of mixed audio versus isolated stems. No synthetic audio or placeholder media. Preview and export must use the same placement timing and mix settings.

Readiness requires the actual audio artifact, valid duration/format, authorized project access, and in-bounds placement. Upload validation, storage, waveform derivation, editor UI, persistence, decoding/mixing, and export tests remain to implement. X05 now covers audio correctness, not a Suno API/license gate.

## Stripe

Until the platform is accepted and credentials supplied, use an isolated `StripeSandboxStub` integration seam. It returns explicit credentials-required/not-verified states, never invented Stripe IDs, hosted checkout links, payment success, credit grants, or real subscription changes. No billing fixtures are seeded into MW2. This is the only exception to the user's no-mocks instruction.

Stripe's [sandbox documentation](https://docs.stripe.com/sandboxes) defines actual sandboxes as isolated Stripe environments. A local stub is not evidence of a working Stripe sandbox integration. The stub has no network or database dependencies.

When credentials arrive: connect actual sandbox Checkout, configure signed webhooks, validate raw-body signatures, persist verified event IDs idempotently, handle duplicate/out-of-order delivery, and reconcile payment basis with ledger grants. Follow [Stripe webhook documentation](https://docs.stripe.com/webhooks). Production payment activation remains a separate release step. Adding a key alone does not prove reconciliation works.
