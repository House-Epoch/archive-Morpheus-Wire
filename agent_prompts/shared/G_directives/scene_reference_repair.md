Repair only the scene fields listed in the targeted repair sheet. Correct only
invalid cross-agent references. Use the exact approved evt_*,
nar_*, loc_*, and cast_* IDs. The `narrative` field must be the approved
nar_* ID, not the narrative description. Never use a bare name as an ID.
Preserve all valid neighboring scene fields and return only
`targeted_repair_schema` JSON patches.
