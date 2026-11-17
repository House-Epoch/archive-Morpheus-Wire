import type { CallmeshRouter } from '../router';
/** The whole callmesh export object, handed to every extension so it never has to resolve the package itself. */
export type CallmeshApi = typeof import('../index');
export interface ExtensionLoadReport {
    loaded: {
        id: string;
        dir: string;
        displayName: string;
    }[];
    failed: {
        dir: string;
        error: string;
        file?: string;
        field?: string;
    }[];
}
/**
 * Where extensions are looked for: every entry of CALLMESH_EXTENSIONS_DIR (split on the platform path delimiter),
 * then `<CALLMESH_STATE_DIR or ~/.callmesh>/extensions`. Only directories that exist are returned.
 */
export declare function defaultExtensionDirs(): string[];
/**
 * Loads every runtime extension in two stages and registers its driver on the router. Never throws: each problem is
 * reported in `failed` with a one-line reason.
 *
 * Stage one reads only data: `<dir>/<id>/callmesh-extension.json` is parsed and checked completely (identity, contract
 * version, capabilities, delivery, entry file). An extension that fails it is never executed. Stage two loads the module
 * (`entry`, plain CommonJS exporting `createDriver(api)`), runs the full driver check, compares the driver with the
 * manifest field by field, and only then registers it. A mismatch is reported with the field that differed and the driver
 * is not registered. `allowOverride` lets an extension replace another extension's id; it never replaces a built-in.
 */
export declare function loadExtensions(router: CallmeshRouter, opts?: {
    dirs?: string[];
    allowOverride?: boolean;
}): ExtensionLoadReport;
//# sourceMappingURL=extension-loader.d.ts.map