---
tags: [type/architecture, project/morpheus-wire]
updated: 2026-09-06
---
# MS Machine Frame Decisions

The `automatic_clear` run policy consumes an exact saved paid frame observation
without introducing an owner checkpoint. It applies to scene openings as well
as later frames. Existing explicit owner decisions and the two legacy review
policies keep their original meaning.

`MachineTakeReviews` rehydrates the observer's immutable request, complete input
and exact image attachments from Storage, then runs the installed Story Atom
and evidence validation. A separate fenced SQL journal records the candidate,
observer input/request/output, machine verdict and exact cloud hashes. A machine
verdict has `actor: machine` and no human reviewer; it never changes a pending
review into a fabricated owner approval.

A valid observation with no blocking differences can advance even when it
contains warnings, uncertainties or an advisory recommendation to review. These
details remain unmodified in the observation and verdict. Frame acceptance pins
both, and the next director receives the previous actual accepted image and
complete observation in its current board/context.

Blocking differences select a stable repair identity derived from that exact
machine verdict. The next director receives the failed image and full machine
feedback, and chooses a meaningful change within the existing paid-call,
repair and observer affordability limits. The system does not relabel this
feedback as a user note. Exhausted funding stops with the purchased image and
observation retained. Invalid media, unknown citations, changed provenance or
an invalid claim cannot be accepted by this policy.

This frame implementation does not turn sparse video samples into full audio
or motion inspection. Automatic clips require their separately versioned full
AV observer pair and its same-run budget obligations before new clip spending.
Stage continuation uses separate recognized jobs so frame and video usages
retain the correct billing identity; queue admission follows real predecessor
wallet settlement and usage closure. A fenced runtime writes an intent, and
the worker's post-completion hook and bounded cloud sweep retry its admission.
A queue outage does not change the already settled stage into a failure.

Every new automatic frame includes the full rolling scene originals and their
observations, plus the exact analysis storyboard from [[MS Rolling Scene Context]].
Version-two coverage capacity counts those future originals and the extra board
before the lane starts. Historical version-one constraints and paid frame input
bytes restore unchanged; an old request is never rebuilt with newer context.

The focused frame tests use real cloud-artifact adapters, exact byte recovery
and the installed Story Atom validation with synthetic Storage, paid rows and
provider results. They prove saved-review replay, source-comparison citations,
warning retention, invalid-proof refusal, stable repair identities and first
scene generate/observe/decision sequencing. SQL and live cloud execution are
separate evidence; these tests do not claim visual quality or a hosted run.

Related: [[MS Frame Acceptance]], [[MS Observer Affordability]],
[[MS Production Run Approval]], [[MS Paid Media and Output]].
