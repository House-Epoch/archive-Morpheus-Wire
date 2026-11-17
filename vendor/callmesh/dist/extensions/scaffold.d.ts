export interface ScaffoldInput {
    id: string;
    displayName?: string;
    binary?: string;
    kind?: 'runtime' | 'builtin';
    targetDir?: string;
    overwrite?: boolean;
    /** Runtime only: write just the manifest into an extension folder that already has its index.js, and touch nothing else. */
    manifestOnly?: boolean;
}
export interface ScaffoldResult {
    id: string;
    kind: string;
    dir: string;
    files: string[];
    nextSteps: string[];
}
/**
 * Writes the starting files for a new driver. `runtime` (default) writes a plain JavaScript extension folder that
 * `loadExtensions` picks up (index.js plus its callmesh-extension.json manifest); `builtin` writes TypeScript into the callmesh repository. The generated runtime
 * skeleton loads and passes every static conformance check as generated.
 */
export declare function scaffoldExtension(input: ScaffoldInput): ScaffoldResult;
//# sourceMappingURL=scaffold.d.ts.map