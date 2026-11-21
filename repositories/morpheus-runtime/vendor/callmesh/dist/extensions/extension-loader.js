"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.defaultExtensionDirs = defaultExtensionDirs;
exports.loadExtensions = loadExtensions;
const state_root_1 = require("../process/state-root");
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const conformance_1 = require("./conformance");
const extension_manifest_1 = require("./extension-manifest");
function isDir(p) {
    try {
        return fs.statSync(p).isDirectory();
    }
    catch {
        return false;
    }
}
/**
 * Where extensions are looked for: every entry of CALLMESH_EXTENSIONS_DIR (split on the platform path delimiter),
 * then `<CALLMESH_STATE_DIR or ~/.callmesh>/extensions`. Only directories that exist are returned.
 */
function defaultExtensionDirs() {
    const dirs = [];
    const fromEnv = process.env.CALLMESH_EXTENSIONS_DIR;
    if (fromEnv) {
        for (const entry of fromEnv.split(path.delimiter)) {
            if (entry.trim())
                dirs.push(path.resolve(entry.trim()));
        }
    }
    dirs.push(path.join((0, state_root_1.defaultStateRoot)(), 'extensions'));
    return [...new Set(dirs)].filter(isDir);
}
function oneLine(e) {
    const text = e instanceof Error ? e.message : String(e);
    return text.split(/\r?\n/)[0].trim() || 'unknown error';
}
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
function loadExtensions(router, opts = {}) {
    const report = { loaded: [], failed: [] };
    let dirs;
    try {
        dirs = opts.dirs ?? defaultExtensionDirs();
    }
    catch (e) {
        report.failed.push({ dir: '(extension directories)', error: oneLine(e) });
        return report;
    }
    for (const root of dirs) {
        let names;
        try {
            if (!isDir(root))
                continue;
            names = fs.readdirSync(root).sort();
        }
        catch (e) {
            report.failed.push({ dir: root, error: `cannot read the extensions directory: ${oneLine(e)}` });
            continue;
        }
        for (const name of names) {
            if (name.startsWith('.') || name.startsWith('_'))
                continue;
            const dir = path.join(root, name);
            if (!isDir(dir))
                continue;
            try {
                // Stage one: data only. No extension code runs until this passes.
                const read = (0, extension_manifest_1.readManifest)(dir, name);
                if ('problem' in read) {
                    const p = read.problem;
                    report.failed.push({
                        dir,
                        file: p.file,
                        field: p.field,
                        error: p.missing
                            ? `${extension_manifest_1.MANIFEST_FILE} is missing, so this folder was not loaded and none of its code ran; add the manifest with: callmesh extension new ${name} --manifest-only --dir "${root}" (then set its fields to what the module declares; see: callmesh extension playbook)`
                            : `${extension_manifest_1.MANIFEST_FILE} field '${p.field}': ${p.message}; not loaded, none of its code ran`,
                    });
                    continue;
                }
                const manifest = read.manifest;
                const entry = path.join(dir, manifest.entry);
                // Stage two: load the module, then hold it to its manifest.
                let mod;
                try {
                    delete require.cache[require.resolve(entry)];
                    mod = require(entry);
                }
                catch (e) {
                    report.failed.push({ dir, file: entry, error: `${manifest.entry} failed to load: ${oneLine(e)}` });
                    continue;
                }
                const createDriver = mod?.createDriver ?? mod?.default?.createDriver;
                if (typeof createDriver !== 'function') {
                    report.failed.push({ dir, file: entry, error: `${manifest.entry} does not export createDriver(api)` });
                    continue;
                }
                let driver;
                try {
                    const api = require('../index');
                    driver = createDriver(api);
                }
                catch (e) {
                    report.failed.push({ dir, error: `createDriver threw: ${oneLine(e)}` });
                    continue;
                }
                if (driver && typeof driver.then === 'function') {
                    report.failed.push({ dir, error: 'createDriver must return the driver itself, not a promise' });
                    continue;
                }
                const problems = (0, conformance_1.staticContractProblems)(driver);
                if (problems.length) {
                    report.failed.push({ dir, file: entry, error: `driver does not fit the contract: ${problems[0]}${problems.length > 1 ? ` (+${problems.length - 1} more)` : ''}` });
                    continue;
                }
                const mismatches = (0, extension_manifest_1.manifestMismatches)(manifest, driver);
                if (mismatches.length) {
                    const first = mismatches[0];
                    report.failed.push({
                        dir,
                        file: path.join(dir, extension_manifest_1.MANIFEST_FILE),
                        field: first.field,
                        error: `module differs from ${extension_manifest_1.MANIFEST_FILE} at '${first.field}': ${first.message}${mismatches.length > 1 ? ` (+${mismatches.length - 1} more: ${mismatches.slice(1).map((m) => m.field).join(', ')})` : ''}; not registered`,
                    });
                    continue;
                }
                try {
                    router.registerProvider(driver, { source: 'extension', replace: !!opts.allowOverride });
                }
                catch (e) {
                    report.failed.push({ dir, error: oneLine(e) });
                    continue;
                }
                report.loaded.push({ id: driver.provider, dir, displayName: driver.displayName });
            }
            catch (e) {
                report.failed.push({ dir, error: oneLine(e) });
            }
        }
    }
    return report;
}
//# sourceMappingURL=extension-loader.js.map