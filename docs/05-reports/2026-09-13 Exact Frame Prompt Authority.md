---
tags: [type/report, project/morpheus-wire, frame-director, verification]
updated: 2026-09-13
status: component-verification-required
---
# Exact Frame Prompt Authority

Lead-authored increment on #788, based on
`7ea55a4f48d14f34c2bb2d686cb6717b6896c007`. The pinned StoryAtom candidate remains
`d9438e1f2ca211553c9360845e029eedeb173814`; no vendor or migration changed here.
Read [[Lead Implementation and Local Verification]] for the owner-directed
workflow: local agents test and report, not implement or silently fix the code.

## Finding and implemented boundary

The existing semantics release explicitly prohibited renderer_prompt and its
decision validator rejected it. The compiler then serialized structured fields
into a JSON prompt. This conflicts with the intended Frame Director's authority
to author a complete provider-facing instruction.

A new, image-only release `ms.frame-prompts/2.0.0` with explicit saved
`CALL.renderer_prompt_policy = ms.frame-prompt-authority/v1` adds that authority.
Its hash-checked shared/frame instructions retain story and reference ownership,
cinematic pacing within the frame allowance, intentional composition and real
cast/location/prop plates with optional prior frames. No tool invocation is
invented and no new user approval, reference certification or budget form appears.

The representation extension copies the installed AgentEnvelopeV2 schema and
adds the required renderer_prompt only to FrameDirectionV2. All semantic fields
remain mandatory. Generate/edit require a nonblank string within the existing
30,000-character image profile limit; reuse requires null and no renderer call.

Actual prompt assembly recognizes the release and rejects missing/mixed policy.
Actual image preparation compares the entire saved schema to the installed vendor
extension before any cloud reference fetch or paid reasoning request. The same
check runs during input restoration. Actual decision validation permits the
extension only under that saved release/policy and validates the prompt without
trimming or rewriting. StoryAtom receives the existing copied envelope projection
with only renderer_prompt removed; the original result and purchased evidence
remain unchanged. The existing compiler's literal-prompt branch then receives
the Director's exact string instead of its legacy structured-JSON reconstruction.

This is wired into preparation/validation, not a standalone unused validator.
It is NOT selected by the current default scheduler. The default semantics release,
old prompt files, old schema interpretation and paid replay paths are unchanged.
The lead still needs to select/persist this contract in the new scene-free
bootstrap and prove run-policy anti-downgrade. Do not activate a production flag
from this component patch.

## Deliberate limits

The current semantic summary contract is retained, including equal top-level and
nested summaries. The separate #134 single-summary composition is not silently
combined here; it needs a coordinated later release and acceptance proof. No
historical response is normalized or rewritten.

Correct prompt text does not excuse invalid semantic fields, altered references,
missing plates or budget authority. A semantic metadata check does not establish
that the prompt or output image successfully realizes every narrative constraint.
Actual visual quality and provider request/output proof remain separate gates.

The existing renderer still has its fixed image profile. Full model/tool choice,
scene-free startup, rolling material preparation, pre-spend frame reservations,
actual new reference-policy construction, single-summary activation, progressive
Studio and finishing remain lead-owned implementation work. Q04 is only a bounded
representation/preparation/compilation increment, not an end-to-end closure of
that requirement or the Q01-Q22 register.

## Executed tests and source integrity

Selected-source Linux/Python 3.13.5 environment. The previous 97-test selected
module bundle was reconstructed and run independently: 97 passed. Candidate
selected-module suite: 117 passed, zero failures/skips, including 20 new pure
schema/policy/manifest/assembly tests. Byte compilation passed for all changed
Python files and the newly added installed-checkout tests.

The three existing source files were checked against full Git blob identities
before editing:
- prompts.py: ac72623c3082430cae34dadb59db4fdd3c7a33b2
- decision.py: 3df18a5665a55cbd6004039120afa61c754fd2e1
- media.py: 7b7328817e8f8820e21330f79741d6633d1dcea5

The new pure tests use a synthetic schema and exact release files. They do not
run the installed vendor, cloud artifact path or image compiler. Thirteen cases
in `tests/test_ms_authored_frame_prompt.py` are WRITTEN BUT UNEXECUTED here; they
exercise the actual pinned vendor, CloudArtifacts with StorageDouble, preparation,
restoration and compiler in a complete checkout. The lead's shell environment
has no full checkout/provider credentials. No complete backend, PostgreSQL,
browser, deployed-image or live-provider result is claimed.

The local test log and a source-hash manifest are provided with this report.
Old test counts belong to their exact previous commits and are not pooled into
an inflated total. No migration, protected-main merge, deployment, paid generation
or cloud runtime mutation occurred.

## Local verifier packet: lead-frame-prompt-20260913-v1

Fetch #788's exact packet head from the lead's handoff comment; confirm the target
base, clean checkout and both vendor pin authorities. Preserve unrelated local
work. Use supported Python 3.12 and installed dependencies, no live credentials.

Run:
```sh
python scripts/bump_story_atom.py --check
python -m pytest tests/test_frame_prompt_contract.py tests/test_ms_authored_frame_prompt.py tests/test_ms_director_semantics_consumer.py tests/test_ms_director_release.py tests/test_ms_director_media.py -q
```

Also run existing paid-director, image-compiler, frame-acceptance/metadata and
recovery suites, plus prior appearance-chain packet tests. Use the repository's
actual full-suite commands and environment to classify broader failures.

Independently prove exact Unicode/whitespace preservation from retained envelope
to compiled prompt; exact ordered image bytes; invalid schema rejected before
cloud reads; absent/incorrect policy rejected; restoration produces the same
input record; old v2 still rejects the extension; dropped negative constraints
and substituted references remain errors. Inspect packaged release files in the
built application, not just the source checkout. Do not buy images to prove this
mechanical contract. Do not alter tests/source/pins to force a pass.

Return LOCAL_VERIFICATION_PASS/FAIL or VERIFICATION_BLOCKED_ENVIRONMENT with exact
SHAs, commands, environment, exit codes, counts, raw logs and a smallest reproducer
for each failure. Mark this component scope separately from NOT_READY_FOR_RELEASE.
The lead fixes all reported code defects. All main/live operations remain HOLD.
