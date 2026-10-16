# Morpheus State Reference Plates

## Purpose
Generate scoped visual variations from an **approved canonical base image**. This skill handles derived appearances for characters, locations and props: clothing, costumes, temporary conditions, controlled ages/identities when expressly authored, seasons, weather, lighting, damage, and comparable visual states.

## Activation
Activate after the six-level Vault graph is verified and the base media for each required subject is approved. Determine the states actually visible in the creator's intended deliverable or selected story scope. Do not expand into an exhaustive wardrobe/season catalog the creator did not request.

## Procedure
1. Query story graph for scoped scenes, beats, subjects, timeline and authored appearances. Identify each distinct state and the graph node/fact requiring it. Deduplicate repeated states; reuse existing approved media.
2. Retrieve the approved base asset and its exact revision as the primary image ingredient, plus any approved style guide and only the other necessary references. A state edit must not proceed without a valid base.
3. Construct a graph-informed edit prompt saying precisely what changes and what remains invariant. Preserve all permanent identity attributes and location/prop geometry except those the creator explicitly authorizes changing. Distinguish intentional metamorphosis from model identity drift. Enforce chronology and state dependencies.
4. Use the active image-edit provider route (documented: GPT Image 2.5 / Flare, fallback Nano Banana 2.1), inspecting live model schemas and authorization. Keep the base image as an actual input, not just words describing it.
5. Prepare the exact request, secure required spending/job permission, and generate only states missing for the creator's requested output.
6. Present outputs with clear state names and their source base for creator inspection. If approved, associate each state asset to its exact node/state and input revisions, preserving source lineage. If rejected, correct the state prompt or relevant graph fact and retry only the affected state.
7. Verify links and dependency health. When the base changes, mark descendant states stale and invalidate only downstream boards/clips that use them, never the entire project by default.

## Invariants
- Base plate = immutable input authority for a generation revision; state plate = derived, versioned output.
- A state plate cannot silently replace the base or change permanent identity.
- Derived variations must match verified graph context and the actual creator-approved production scope.
- Save provenance (base asset ID/revision, graph revision, style revision, model/route, prompt, output ID, approvals).
- No cost incurred without the service's required approval.

## Required finalization: tag before downstream use
After the creator approves a base/state reference for any character, location or prop, invoke `skills/morpheus_reference_identity_tagging/SKILL.md` and its deterministic raster step. This is mandatory for creator-uploaded and provider-generated source images alike. Keep the original approved image as authority; create, verify, and persist a separate subject-name-tagged derivative with graph cid and source revision. Only a verified tagged derivative is eligible as a Director Board/video ingredient. If image processing or persistence fails, the reference remains approved but **not ingredient-ready**. Do not bypass the tag or regenerate an unrelated substitute.
