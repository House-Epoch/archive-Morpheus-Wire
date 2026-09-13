# Disposable Linux backend verification environment

Candidate: `fed20a1a2f402203aa0e8a03adfc53e15ef6d8e9`.
Story Atom: `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`.

Local Docker container: `mw-review-python312-20260913`, based on the already
available `python:3.12-slim` image
`sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a`.
Python is 3.12.14. This is Debian Linux ARM64, **not** GitHub's Ubuntu AMD64
runner; the platform difference remains explicit. Hosted checks remain separate.

The host's repository Git object stores were mounted read-only as `/sourcegit`
and `/vendorgit`. The exact candidate and vendor commits were cloned into
disposable `/review` scratch using local Git. No host environment, production
credentials, or application data were passed into the container. The only
writable host mount is this evidence directory. No production image was built.

Setup commands, run inside the container:

```sh
apt-get update
apt-get install -y --no-install-recommends git ffmpeg
git clone --shared --no-checkout /sourcegit /review
git -C /review checkout --detach fed20a1a2f402203aa0e8a03adfc53e15ef6d8e9
git clone --shared /vendorgit /review/vendors/story_atom
git -C /review/vendors/story_atom checkout --detach d050322f5b1fcf96f141b0a1b4e1cd1e837e0251
cd /review
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
python -m pip check
```

Both unchanged requirements files installed successfully. `pip check` reported
no broken requirements. Every production requirement specifier is satisfied in
`linux-dependency-comparison.json`; resolved versions are preserved in
`linux-python-dependencies.txt`. Setup output is in `linux-setup.txt`.

Pin and prompt preflight completed with exit 0 (`linux-preflight.txt`):

```sh
python scripts/bump_story_atom.py --check
python docs/02-redesign/ms-handoff/checks/build_director_prompts.py --check
python docs/02-redesign/ms-handoff/checks/validate_director_prompts.py
```

The backend test environment matches the workflow's eight declared variables:
projects `/tmp/projects`, logs `/tmp/logs`, construction mode `full`, preferred
spatial `0`, spatial backend `native3d`, native3d required `0`, live smoke `0`,
and network tests `0`. `NO_COLOR=1` is additional formatting only.

```sh
python -m pytest tests/ -m "not live and not network and not e2e" --tb=short -q --junitxml=.artifacts/backend-junit.xml
python scripts/ci_compare_failures.py --junitxml .artifacts/backend-junit.xml
```

Completed results:

- Full frozen `fed20a1a` run: **4808 passed, 1 failed, 6 skipped, 1 deselected**,
  two unawaited-coroutine warnings, 824.84 seconds. Pytest and baseline comparison
  each exited 1. The sole failure was
  `test_run_stage1_resumes_complete_checkpoint_without_provider_calls`, whose
  fixture omitted the newly required saved intake policy. Logs and JUnit are
  `linux-backend-full.txt` and `linux-backend-junit.xml`.
- Explicit frozen package suite: **10 passed**, exit 0. Package repeat exited 0
  with exact trace `2d93bbc7d15d9a6830b0de1fb00e43db375dd6a5c3e0bab29045b9b91d885649`
  (`linux-frozen-package.txt`). This is fixture proof, not generated live output.
- After all original tests completed, checked out
  `3a98a9ca1ef2712f450229b6f516336ec7552789`. The exact Git diff contains only five
  added fixture lines in `tests/test_storyatom_readiness.py`; production code is
  unchanged. Ran **137 tests, all passed**, exit 0:
  `python -m pytest -q tests/test_storyatom_readiness.py tests/test_supabase_pipeline_worker_ops.py tests/test_worker_pipeline_command.py --tb=short`.
  SHA, diffstat and output are in `linux-final-delta.txt`. The two worker source
  inspection tests that failed during the changing Windows working tree also
  passed in the frozen Linux full run and this focused run.
- Clean-environment `pip-audit --strict --desc` completed with exit 1 and reported
  **12 advisory entries in one package, base-image pip 25.0.1**. This is an audit
  finding, not the Windows private-editable-package resolution failure. The CI
  audit step is non-blocking. Exact findings are in `linux-python-audit.txt`;
  no requirements or package versions were changed to suppress findings.

The full suite was not rerun at `3a98a9ca`; coverage combines the frozen full run
with the verified test-only delta and all affected tests. Evidence is preserved
on the host; the disposable container was stopped and removed afterward.
No hosted CI, deployment, or live product proof is claimed.
