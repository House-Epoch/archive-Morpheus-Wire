/** The file in an extension's folder that declares what the extension is. Read as data before any extension code runs. */
export declare const MANIFEST_FILE = "callmesh-extension.json";
export declare const MANIFEST_VERSION = 1;
export interface ExtensionManifest {
    manifestVersion: number;
    id: string;
    displayName: string;
    contractVersion: number;
    /** The module file in the same folder; plain CommonJS exporting createDriver(api) */
    entry: string;
    capabilities: {
        confinement?: string;
        mcpCapable?: boolean;
        supportsToolless?: boolean;
        supportsEffort?: boolean;
        inheritEnv?: string[];
        /** true when the module's driver has a listModels function */
        listModels?: boolean;
    };
    delivery: {
        promptRoute: string;
        systemOnArgv: boolean;
    };
}
export interface ManifestProblem {
    file: string;
    field: string;
    message: string;
    /** true when the manifest file does not exist (as opposed to being invalid) */
    missing?: boolean;
}
/** What the scaffold writes for a new extension: the declaration that matches the generated index.js. */
export declare function defaultManifest(id: string, displayName: string): ExtensionManifest;
/**
 * Stage one of loading: reads `<dir>/callmesh-extension.json` as data and checks every field. Executes no extension
 * code. Returns the manifest, or the first problem found (naming the file and the field).
 */
export declare function readManifest(dir: string, folderName: string): {
    manifest: ExtensionManifest;
} | {
    problem: ManifestProblem;
};
/**
 * Stage two check: what the loaded module's driver actually exports against what the manifest declared. Returns one
 * entry per field that differs, in manifest field names.
 */
export declare function manifestMismatches(manifest: ExtensionManifest, driver: Record<string, unknown>): {
    field: string;
    message: string;
}[];
//# sourceMappingURL=extension-manifest.d.ts.map