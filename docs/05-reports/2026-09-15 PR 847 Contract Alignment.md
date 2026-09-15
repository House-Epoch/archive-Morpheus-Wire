---
tags: [type/report, area/production]
updated: 2026-09-15
---
# PR 847 Contract Alignment

## Revisions and outcome

Reviewed original PR head `be0e13a338950d967265540c42605dca474037cc` against main
`d63104dcdf4c245f4256ea0104187336b8f20b6e`. Story Atom remains pinned at
`47f991211042a25283ae89ab93477ff4ec1e0a3f`; pin, gitlink and initialized checkout agree.

The correction retains Scene/Beat/EVT authorship and documents the normalized
frame/clip assignment in [[MS Normalized Production Handoff]]. It fixes lossy
retry translation, arbitrary local coverage selection, catalog/original input
incompatibility, catalog capacity counting, workflow-sentinel persistence and
machine-versus-human failure ownership. New transport behavior is explicitly
marked so archived director/observer request representations remain unchanged.

## Independent review

An Astra sub-agent at requested high reasoning effort reviewed the contract and
recovery paths, implemented the bounded catalog correction, and reviewed the
primary agent's identity, assignment, failure-classification and sentinel fixes.
The primary agent inspected the catalog patch and requested an additional archived
observer replay review; that review found and fixed a missing compatibility gate.
Final review reported no remaining blocking findings in the corrected scope.
This is agent code review and offline verification, not live production proof.

## Validation evidence

- Broad selected frame/director/production/recovery suite: 456 passed, 3 failed.
  The three failures were in the envelope-summary test double, which lacked the
  now-used transport method; the old inspection-union expectation also required
  updating to assert that no observation claim is invented. That module and its
  related classification/cache modules then passed all 9 tests.
- Later worker-outcome/identity/cache/summary checks: 61 passed.
- Astra media/rolling/semantics/observer/paid suite: 60 passed; additional archived
  observer and cold catalog/edit checks: 8 passed.
- Final consolidated correction suite: 180 passed in 126.94 seconds.
- Vendor pin check: passed.
- Generated emit leaf drift check: passed, no drift.
- Director prompt checks: 26 checks, 14 expected accepts and 12 expected rejects,
  zero failures. No model/media scenarios were run by that checker.
- Changed Python modules compile; git diff --check passes.

The original PR's historical full-suite report (4,882 passed, 19 failed, 7 skipped)
was supplied by the prior agent and was not independently reproduced here. Do not
call the full repository suite green or classify its failures as resolved.

## External gates and remaining limits

GitHub CI run `35030856611` did not start its backend, frontend, SQL or Playwright
jobs. GitHub annotations report recent account payments failed or the spending
limit needs increasing. This is an external CI execution blocker, not a test result.

No production worker was started, no live job was resumed, no deployment was made,
and no paid provider call was made in this correction. Hosted UI, rendering quality,
full film completion and production recovery remain unverified in this session.

Original candidate images still hydrate under existing bounded byte limits; this
patch does not add lazy image retrieval. Existing malformed saved responses may
need contract repair now that inspection claims are no longer fabricated, while
their paid artifacts and settlement stay intact. Upstream numeric Scene selection
versus pacing-guidance policy remains separately documented; no authored story
selection was rewritten to resolve that policy discrepancy.
