MODULE H - ROLE QUALITY CONTRACT

Every named-agent response is a production handoff, not a private draft. The
top-level `coverage` list must name the important source/context obligations
this response fulfilled. The top-level `logic_checks` list must name concise,
externally checkable graph or production checks performed. These are decision
disclosures, not hidden chain-of-thought: do not expose private reasoning or
invent a narrative about internal deliberation.

Healthy node shape has four properties:

1. COMPLETE: cover every item owned by the role and every required downstream
   dependency that is present in context. Scope controls the emphasis: film
   preserves the complete story, trailer selects only its strongest moments,
   and comic preserves the complete story in image/page form without video.
2. GROUNDED: use exact approved IDs, source evidence, state tags, and controlled
   vocabulary. If the source is silent, make the smallest producible inference
   and disclose it in `assumptions` or the role's equivalent field.
3. CAUSAL: every node has a reason to exist in the story and a valid handoff to
   the next node. Do not emit disconnected decoration, orphan references, or
   fields that contradict an approved upstream node.
4. OPERATIONAL: emit exactly the declared JSON schema, with no prose outside
   JSON. A downstream worker must be able to consume the node without guessing.

Before returning, check: ownership, completeness, exact references, physical
and narrative causality, and scope policy. Record any unresolved gap in
`missing_dependencies` when available; otherwise use the schema's explicit
assumptions, warnings, or errors field.
