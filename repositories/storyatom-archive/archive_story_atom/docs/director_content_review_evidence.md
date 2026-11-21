# Single-summary dependency review evidence

Status: prepared dependency, not release clearance. Publication is assigned by
[Morpheus director decision](https://github.com/House-Epoch/morpheus-wire/pull/785#issuecomment-5652000845).
The downstream candidate remains [PR #785](https://github.com/House-Epoch/morpheus-wire/pull/785).

## Exact code and executed checks

- Branch: `feat/director-single-summary`.
- Implementation head: `e90c244f4fbfaad04528e14debb6d02cbad6ad7f`.
- Base and independently fetched upstream main:
  `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`.
- The publication commit adds only this evidence and compatibility documentation;
  runtime and tests retain the tested implementation bytes.
- Windows ARM64, Python 3.12.10, jsonschema 4.26.0, referencing 0.37.0.
  An isolated virtual environment exposes existing system packages; no provider
  credentials or network calls are needed by these tests.

Executed September 13, 2026 from the vendor worktree:

```text
.venv/Scripts/python.exe -B -m unittest tests.test_ms_direction_content
Ran 13 tests in 14.730s
OK
Exit code: 0

.venv/Scripts/python.exe -B -m unittest discover -s tests -p 'test_ms*.py'
Ran 158 tests in 25.444s
OK
Exit code: 0

git diff --check
Exit code: 0
```

These are offline contract tests with synthetic fixtures and real subprocess
validation. They do not establish hosted CI, provider output quality, cloud
recovery, ledger reconciliation or production readiness. No full upstream-suite
pass is claimed. No deployment, migration or paid generation occurred.

## Versioned downstream impact plan

See [contract specification](director_content_composition.md) and
[composition tests](../tests/test_ms_direction_content.py).

1. Review this upstream extension before publishing a consumer pin change.
   Existing `direction` and `video_direction` operations stay strict. New
   `storyatom.director_content/v1` preparation supplies the exact response schema
   and instruction: author the envelope summary once; omit its nested copy.
2. In a separate reviewed Morpheus change, add an immutable prompt release
   (proposed `ms.director-semantics/2.1.0`) and explicit new-run policy selection.
   Existing 2.0.x releases and saved requests must retain their exact schemas and
   instructions. Do not select composition merely from the installed vendor pin.
3. Freeze prepared policy/context/schema with the cloud request before purchase.
   Preserve raw provider responses, parsed original output, receipts and charges.
   Store the composed derivative separately with its content hashes and exact
   source artifact references. Never replace a settled response artifact.
4. Review durable consumer acceptance binding separately: owner, run, revision,
   attempt, fencing token, policy and source references must agree. Hashes alone
   do not authorize acceptance. No historical-response conversion SQL belongs
   in this dependency or its automatic migration path.
5. Prove new-request frame and video composition through the installed runner,
   cold restoration, repeated acceptance and concurrent/stale claims. Prove
   existing saved requests remain strict and semantic disagreement still fails.
   Paid summary-repair must not be an alternative interpretation of new-policy
   requests. Preserve bounded legacy recovery and money admission independently.
6. Only after dependency and consumer review may separately authorized release
   steps proceed. A bounded live output/recovery proof remains a later gate.

Compatibility risks: consumer prompts still requesting two summaries will fail
this opt-in schema; consumers must dispatch from the saved policy, not the current
default. Derivatives must not masquerade as purchased responses. The extension
does not resolve missing content, story contradictions or historical ambiguity.
