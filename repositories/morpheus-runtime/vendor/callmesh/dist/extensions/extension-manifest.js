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
exports.MANIFEST_VERSION = exports.MANIFEST_FILE = void 0;
exports.defaultManifest = defaultManifest;
exports.readManifest = readManifest;
exports.manifestMismatches = manifestMismatches;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const driver_schema_1 = require("../providers/driver-schema");
/** The file in an extension's folder that declares what the extension is. Read as data before any extension code runs. */
exports.MANIFEST_FILE = 'callmesh-extension.json';
exports.MANIFEST_VERSION = 1;
const MANIFEST_MAX_BYTES = 64 * 1024;
const TOP_FIELDS = ['manifestVersion', 'id', 'displayName', 'contractVersion', 'entry', 'capabilities', 'delivery'];
const CAPABILITY_FIELDS = [...Object.keys(driver_schema_1.CAPABILITY_SCHEMA), 'listModels'];
function isPlainObject(v) {
    return typeof v === 'object' && v !== null && !Array.isArray(v);
}
/** What the scaffold writes for a new extension: the declaration that matches the generated index.js. */
function defaultManifest(id, displayName) {
    return {
        manifestVersion: exports.MANIFEST_VERSION,
        id,
        displayName,
        contractVersion: driver_schema_1.DRIVER_SCHEMA_VERSION,
        entry: 'index.js',
        capabilities: { confinement: 'folder-only', mcpCapable: false, listModels: false },
        delivery: { promptRoute: 'argv', systemOnArgv: false },
    };
}
/**
 * Stage one of loading: reads `<dir>/callmesh-extension.json` as data and checks every field. Executes no extension
 * code. Returns the manifest, or the first problem found (naming the file and the field).
 */
function readManifest(dir, folderName) {
    const file = path.join(dir, exports.MANIFEST_FILE);
    const bad = (field, message, missing = false) => ({ problem: { file, field, message, missing } });
    let stat;
    try {
        stat = fs.statSync(file);
    }
    catch {
        return bad('(file)', `${exports.MANIFEST_FILE} does not exist`, true);
    }
    if (!stat.isFile())
        return bad('(file)', `${exports.MANIFEST_FILE} is not a file`);
    if (stat.size > MANIFEST_MAX_BYTES)
        return bad('(file)', `${exports.MANIFEST_FILE} is larger than ${MANIFEST_MAX_BYTES} bytes`);
    let raw;
    try {
        raw = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^﻿/, ''));
    }
    catch (e) {
        return bad('(file)', `${exports.MANIFEST_FILE} is not valid JSON: ${(e instanceof Error ? e.message : String(e)).split(/\r?\n/)[0]}`);
    }
    if (!isPlainObject(raw))
        return bad('(file)', `${exports.MANIFEST_FILE} must hold one JSON object`);
    for (const key of Object.keys(raw)) {
        if (!TOP_FIELDS.includes(key))
            return bad(key, `field '${key}' is not in manifest version ${exports.MANIFEST_VERSION} (known: ${TOP_FIELDS.join(', ')})`);
    }
    if (raw.manifestVersion !== exports.MANIFEST_VERSION)
        return bad('manifestVersion', `must be ${exports.MANIFEST_VERSION} (found ${JSON.stringify(raw.manifestVersion)})`);
    if (raw.contractVersion !== driver_schema_1.DRIVER_SCHEMA_VERSION) {
        return bad('contractVersion', `must be ${driver_schema_1.DRIVER_SCHEMA_VERSION}, the driver contract version this callmesh supports (found ${JSON.stringify(raw.contractVersion)})`);
    }
    if (typeof raw.id !== 'string' || !driver_schema_1.PROVIDER_ID_PATTERN.test(raw.id)) {
        return bad('id', `must be a string matching ${driver_schema_1.PROVIDER_ID_PATTERN} (found ${JSON.stringify(raw.id)})`);
    }
    if (raw.id !== folderName)
        return bad('id', `'${raw.id}' does not equal the folder name '${folderName}'`);
    if (typeof raw.displayName !== 'string' || !raw.displayName.trim() || raw.displayName.length > 80 || /[\u0000-\u001f]/.test(raw.displayName)) {
        return bad('displayName', 'must be a non-empty single-line string of at most 80 characters');
    }
    if (typeof raw.entry !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._-]*\.js$/.test(raw.entry)) {
        return bad('entry', `must be a file name ending in .js with no folder part (found ${JSON.stringify(raw.entry)})`);
    }
    const entryPath = path.join(dir, raw.entry);
    try {
        if (!fs.statSync(entryPath).isFile())
            return bad('entry', `'${raw.entry}' is not a file`);
        const real = fs.realpathSync(entryPath);
        const rel = path.relative(fs.realpathSync(dir), real);
        if (rel.startsWith('..') || path.isAbsolute(rel))
            return bad('entry', `'${raw.entry}' resolves outside the extension folder`);
    }
    catch {
        return bad('entry', `'${raw.entry}' does not exist in this folder`);
    }
    if (!isPlainObject(raw.capabilities))
        return bad('capabilities', 'must be an object (it may be empty)');
    for (const [key, value] of Object.entries(raw.capabilities)) {
        if (!CAPABILITY_FIELDS.includes(key)) {
            return bad(`capabilities.${key}`, `capability '${key}' is not in the driver schema version ${driver_schema_1.DRIVER_SCHEMA_VERSION} (known: ${CAPABILITY_FIELDS.join(', ')})`);
        }
        const type = key === 'listModels' ? 'boolean' : driver_schema_1.CAPABILITY_SCHEMA[key];
        const problem = (0, driver_schema_1.capabilityTypeProblem)(key, type, value);
        if (problem)
            return bad(`capabilities.${key}`, problem);
    }
    if (!isPlainObject(raw.delivery))
        return bad('delivery', 'must be an object with promptRoute and systemOnArgv');
    for (const key of Object.keys(raw.delivery)) {
        if (key !== 'promptRoute' && key !== 'systemOnArgv')
            return bad(`delivery.${key}`, `field '${key}' is not in manifest version ${exports.MANIFEST_VERSION} (known: promptRoute, systemOnArgv)`);
    }
    if (typeof raw.delivery.promptRoute !== 'string' || !driver_schema_1.PROMPT_ROUTES.includes(raw.delivery.promptRoute)) {
        return bad('delivery.promptRoute', `must be one of ${driver_schema_1.PROMPT_ROUTES.join(', ')} (found ${JSON.stringify(raw.delivery.promptRoute)})`);
    }
    if (typeof raw.delivery.systemOnArgv !== 'boolean')
        return bad('delivery.systemOnArgv', 'must be a boolean');
    return { manifest: raw };
}
function same(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
}
/**
 * Stage two check: what the loaded module's driver actually exports against what the manifest declared. Returns one
 * entry per field that differs, in manifest field names.
 */
function manifestMismatches(manifest, driver) {
    const out = [];
    const diff = (field, declared, actual) => {
        if (!same(declared, actual)) {
            out.push({ field, message: `the manifest declares ${JSON.stringify(declared) ?? 'nothing'} but the module exports ${JSON.stringify(actual) ?? 'nothing'}` });
        }
    };
    diff('id', manifest.id, driver.provider);
    diff('displayName', manifest.displayName, driver.displayName);
    for (const name of Object.keys(driver_schema_1.CAPABILITY_SCHEMA)) {
        diff(`capabilities.${name}`, manifest.capabilities[name], driver[name]);
    }
    diff('capabilities.listModels', manifest.capabilities.listModels === true, typeof driver.listModels === 'function');
    let limit = {};
    try {
        limit = driver.deliveryLimit.call(driver) ?? {};
    }
    catch {
        /* an unusable deliveryLimit is reported by the contract check */
    }
    diff('delivery.promptRoute', manifest.delivery.promptRoute, limit.promptRoute);
    diff('delivery.systemOnArgv', manifest.delivery.systemOnArgv, limit.systemOnArgv);
    return out;
}
//# sourceMappingURL=extension-manifest.js.map