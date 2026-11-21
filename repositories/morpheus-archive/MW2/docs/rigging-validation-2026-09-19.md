# Humanoid rigging implementation and evidence

The documented Meshy rigging route accepts a retained textured Image-to-3D task and measured height. Its supported anatomy is a standard humanoid biped with clear limbs. This implementation uses `POST /openapi/v1/rigging` with `input_task_id` and `height_meters`, records one submission journal, then polls only a known task. It does not silently submit again after an uncertain response. [Meshy rigging documentation](https://docs.meshy.ai/en/api/rigging)

Approval reserves five native Meshy credits from an explicitly recorded allowance and checks the actual provider balance. Provider-reported consumed credits settle once. Unknown submissions retain their hold; cancellation cannot publish a late result. Native credits remain distinct from USD and the customer credit ledger.

The source model stays immutable. A successful result is downloaded privately and validated as a self-contained textured GLB with one skin, 16–256 unique named joints, valid inverse bind matrices, normalized rest rotations, and supported rest scale. Original bytes, normalized scene bytes, extracted textures, source pins, and provider evidence are retained. The rigged artifact receives a new representation revision; no old model silently changes its geometry.

The model panel offers actual GLB orbit and temporary local bone rotation for review. A user must map all sixteen required humanoid joints, specify supported rest-angle limits, record review notes, and confirm rest pose, mapping, and skin deformation inspection. The resulting immutable profile pins the exact rig, representation, and artifact revisions. A saved profile enables static joint posing only. It does not establish locomotion, IK, attachment constraints, or motion readiness.

The shared spatial evaluator resolves original GLTF node names through loader associations, independently clones skinned instances, and applies local rest deltas as `restQuaternion × deltaQuaternion`. It rejects mismatched profile/artifact revisions, unknown or unreviewed joints, excessive angles, and rest hierarchy/transform mismatches. The viewport, captures, and renderer consume the same profile.

Validation performed without paid provider calls:

- Actual isolated textured/skinned GLB binary validation, retained original bone names, and normalized scale.
- Rejection of duplicate bones and missing inverse bind evidence.
- Complete and unique semantic mappings, reviewed limits, explicit review flags, and unknown-bone rejection.
- PostgreSQL cancellation/late native-credit evidence settles a five-credit rig once and preserves unknown submissions.
- SQL triggers reject rig/profile publication when immutable source pins do not match.
- Full additive migration chain and RLS checks; API, web, and contracts TypeScript checks.
- The spatial owner separately tested actual skin deformation, independent skeleton clones, and different rest/posed frame hashes through the headless video renderer.

No generated humanoid or paid rig output has been validated in the live app by this implementation task. Native-browser review of live UI and any separately authorized provider run must be recorded with its actual outcome before claiming the rig path is verified end to end.
