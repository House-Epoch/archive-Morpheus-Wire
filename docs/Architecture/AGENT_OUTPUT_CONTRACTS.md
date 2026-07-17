# Agent Output Contracts

Every live structured agent has a stable schema name in
`agent_prompts/contracts.json`. The runtime validates the Draft 2020-12 schema
before provider contact and validates the parsed response against the same
schema before application.

Text agents use the strict `{ "text": "..." }` wrapper. The documented Phase-1
weak-provider marker-DSL route is the only intentional exception. Structured
agent failures must retain the provider/request correlation, schema name,
validation result, and content-free error metadata in the operational ledger.

New contracts must be added to `agent_prompts/contracts.json`, covered by
schema/structured-response tests, and referenced by the active graph-v5 phase
that owns the output. Compatibility prompts may remain for migration, but
they must not become a new graph-v5 write surface.
