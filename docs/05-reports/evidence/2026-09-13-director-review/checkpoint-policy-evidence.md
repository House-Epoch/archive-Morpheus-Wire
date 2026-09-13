# Offline checkpoint-policy runner proof

Prepared on `codex/pipeline-contract-alignment`, parent candidate
`f82f020a0a0d74e74f306dbfe841038283ce6a2c`, with additional uncommitted classifier/projection changes and test
`tests/test_checkpoint_policy_vendor_boundary.py`. Integration must identify the
final SHA containing this test; this is not evidence of a deployed candidate.

Environment: Windows ARM64, Python 3.12.10, pytest 9.0.3. No command-level
environment overrides. The test explicitly imports the repository's installed
Story Atom package and verifies its import location. Story Atom checkout pin:
`d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`.

Command from repository root:

```text
python -m pytest -q tests/test_checkpoint_policy_vendor_boundary.py tests/test_strict_authoring_frontier.py tests/test_storyatom_adapter.py tests/test_storyatom_authoring_checkpoint.py tests/test_orchid_authoring_recovery.py tests/test_source_authority.py tests/test_sidecar_pipeline_jobs.py --tb=short
```

Result: **170 passed, 1 skipped**, exit code **0**. Sanitized terminal output:
`checkpoint-policy-tests.txt`. This focused evidence belongs to the backend test
job's authoring/recovery slice; it is not a substitute for all four CI jobs.

The new test runs real vendor intake, CLI policy resolution, `WaveRunner.run`,
the recovery barrier, wave scheduling, and status/report persistence. Fixture
files are published through `CloudArtifacts` using **StorageDouble**, original
scratch is discarded, and the files are rehydrated into replacement scratch.

- Strict intake with current balanced configuration resumes wave 3.5 only,
  preserving the saved strict policy and never dispatching DLGX.
- Balanced intake with current strict configuration cannot waive absent wave
  3.2. It selects the full outline wave plan and dispatches DLGX under the saved
  balanced policy.
- Every actual scheduler dispatch observes the saved policy and
  `resume_incomplete=True`; saved authoring-call rows remain identical.
- Missing policy reports `restore its cloud checkpoint`; the actual worker
  classifier now identifies `storyatom_checkpoint_policy` and the API projection
  returns failed/system-owned, `retryable=false`, `action=none`, and guidance to
  restore original cloud settings while preserving work. Previously this error
  fell through to unknown and displayed generic retry. The companion tests
  reject malformed policy and scope/identity mismatch before execution.

Limits: semantic agent dispatch is explicitly stubbed at `run_agent`; provider
transport is guarded to fail if reached. These are scheduler/recovery proofs,
not model-response validation, successful story completion, provider receipt
reconciliation, networked Storage recovery, or live acceptance. The adapter to
CLI bridge runs in-process on a thread; this does not prove subprocess transport.
The new test does not claim duplicate-command idempotency. No live access,
paid request, migration, pin change, deployment, or commit was performed.

Production-code scope: `workers/supabase_pipeline_worker.py` adds the named
classification and terminal recovery payload; `web/sidecar_pipeline_jobs.py`
adds matching ownership, human-readable guidance and nonretry projection,
including rows without explicit recovery flags. No automatic retry is offered.
