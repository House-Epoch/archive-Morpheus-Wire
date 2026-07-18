Spatial Act fields are operational handoff data, not narrative prose.

- `beat_id` is the exact graph beat ID.
- `t` is the opening act timestamp in seconds.
- `lines` are cast-only SpatialLang A statements against the already-built
  canonical location serialization. They may place, pose, face, or relate cast
  spawns, but may not author BUILD geometry or cameras.
- The `spatial_beat_acts` input slice is authoritative. Its scene, beat,
  location, canonical world hash, spawn map, states, and existing act remain
  aligned through compilation and frame resolution.
- `coverage` and `logic_checks` name concise checks the downstream compiler can
  verify; they are not chain-of-thought.
- `assumptions` disclose bounded staging choices. `missing_dependencies` lists
  only concrete blockers.
