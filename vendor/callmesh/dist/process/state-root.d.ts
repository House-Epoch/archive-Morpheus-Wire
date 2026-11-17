/**
 * Where the engine keeps its saved state: CALLMESH_STATE_DIR when it is set, else `~/.callmesh`.
 *
 * Under a test (the test runner's own marker is present, or CALLMESH_FORBID_DEFAULT_STATE=1) reaching the default folder is a
 * mistake, never a choice: it is the real user profile. This throws instead, so a test that forgot to give its engine a state
 * folder fails loudly rather than writing into somebody's saved state.
 */
export declare function defaultStateRoot(): string;
//# sourceMappingURL=state-root.d.ts.map