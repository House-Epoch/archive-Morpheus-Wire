# Director semantics v2

The opt-in contract is `storyatom.director_semantics/v2`. It applies only to new,
explicitly authored objects. Legacy MS-HANDOFF 1.0.0 and ms.video-tools/2.0.0
remain unchanged; the new VideoToolDecision uses ms.video-tools/3.0.0.

## Authority

Story Atom retains chronology, action order, dialogue text and timing, existing
clocks and temporal dependencies. New ClipPlan and ClipIntent objects carry an
explicit duration_authority. Fixed duration equals both envelope bounds. Selectable
timing delegates only target_duration_ms inside the envelope and above the locked
dialogue floor. Existing W10 clocks remain fixed. An explicit duration lock cannot
become delegation. Performance authoring must retain the planner envelope exactly.

Video Director must retain authored negative constraints, reference restrictions,
all unchanged baseline fields and explicit locks. Selectable timing requires a
nonempty duration_reason. The provider compiler owns normalization of the semantic
target to an actual supported duration; Story Atom only validates narrative authority
and necessary capability-range intersection. Discrete feasibility and payment guards
must be proven in Morpheus before production release.

ReferenceBindingV2 retains identity, role and reason and adds optional preserve,
allow_change and exclude_inheritance arrays. Malformed or contradictory constraints
are rejected. Selected bindings cannot discard authored preserve/exclusion rules or
expand authored change permissions. NegativeConstraintsV2 is a semantic ordered array,
not native provider syntax. Frame strategy metadata uses existing generate/edit/reuse
operations, including bounded angle/state variations.

## Version and recovery

Use director_contract_version on the fresh runtime to select new production schemas.
Prepared requests retain it at the top level and in their hashed runtime context.
CoveragePlanV2, FrameIntentV2, ClipIntentV2 and Director outputs retain explicit version
identity; new clip plans/lanes use v2 formats. Default schema queries and unversioned
requests still use legacy contracts. The existing subprocess operations are retained.

Acceptance reconstructs its expected schema from the immutable saved request, not
current deployment defaults. Target-context validation binds the exact accepted clip
plan, its hash, version and duration authority. There is no automatic migration or
upgrade operation. Existing coverage identity composition remains separate from version
selection and still preserves archived raw request/response evidence.

## Files

- storyatom/contracts/director-v2.schema.json: new semantic component definitions.
- storyatom/contracts/director_semantics.py: version selection, derived schema and authority checks.
- storyatom/contracts/__init__.py: explicit new-type validation, unchanged legacy dispatch.
- storyatom/contracts/__main__.py: existing subprocess schema operations with explicit opt-in.
- storyatom/contracts/production_authoring.py: versioned coverage, acceptance and target context.
- storyatom/contracts/clip_authoring.py: planner/performance envelope ownership and archived clocks.
- storyatom/contracts/direction.py: explicit Director version and unchanged lock enforcement.
- storyatom/contracts/video.py: new wrapper and range capability checks.
- agent_prompts/shared_context/ms_director_semantics_v2.md: source-owner and delegated pacing rules.
- tests/test_ms_director_semantics_v2.py, tests/test_ms_director_duration_v2.py,
  tests/test_ms_clip_authoring_v2.py: focused regressions.

## Evidence

**PROVEN BY CONTRACT TEST:** 138 MS contract tests passed, including 27 added tests.
Legacy baseline was 111 passing tests. Tests cover legacy strictness, optional reference
semantics, negative constraints, fixed/selectable timing, bounds/dialogue floors,
rationale, unexpanded locks, accepted planner ownership, version-preserving saved
requests, frame strategies and rejection of known provider range conflicts. CPython
3.12 compile checks and git diff --check passed.

**PROVEN BY MORPHEUS TEST:** 61 draft consumer normalization/recovery tests passed,
including 18 new duration cases and the real lane guard proving a fixed unsupported
duration makes no Director/media reservation or provider call. The standalone helper
preserves semantic versus execution duration and does not mutate ClipIntent. Full
consumer integration, reference compilation and new-version recovery remain pending.

**PROVEN BY STATIC TRACE:** shared legacy definitions are copied, never widened;
new type selection is explicit. Existing source closure, chronology, visual locks,
clock ownership and exact raw-request hashing remain in the acceptance path.

**UNPROVEN UNTIL NATIVE LIVE RUN:** accepted frame ? subsequent Frame Director
context ? accepted clip ? subsequent production continuation using this new version.

## Remaining consumer work

Exact published vendor pin; immutable run version; Director prompts; provider duration
normalization and semantic compilation; Morpheus-owned observed state; derived Visual
Chronicle; repair taxonomy; diagnostic propagation; relevant full CI; deployment and
fresh native canary. No observation, provider, financial or workflow authority is added
to Story Atom. No production readiness is claimed by this upstream contract release.
