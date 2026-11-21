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
exports.ACCESS_FLAGS = exports.ACCESS_USAGE = exports.ENV_KEY_PATTERN = exports.SELECTION_USAGE = exports.WEIGHT_WORDS = exports.EFFORT_WORDS = void 0;
exports.selectionProperties = selectionProperties;
exports.argSelection = argSelection;
exports.flagSelection = flagSelection;
exports.parseEnvObject = parseEnvObject;
exports.parseEnvPairs = parseEnvPairs;
exports.flagEnv = flagEnv;
exports.readTextFile = readTextFile;
exports.flagTextOrFile = flagTextOrFile;
exports.hideEnvValues = hideEnvValues;
exports.flagAccess = flagAccess;
exports.refuseUnknownFlags = refuseUnknownFlags;
const fs = __importStar(require("node:fs"));
const selection_1 = require("../selection/selection");
const resolve_1 = require("../selection/resolve");
const registry_1 = require("../ops/registry");
/** The only effort words of the contract. A program's own level names (xhigh, max, ultra, ...) are asked for with nativeEffort. */
exports.EFFORT_WORDS = selection_1.EFFORTS;
/** The only weight words of the contract. */
exports.WEIGHT_WORDS = selection_1.WEIGHTS;
/** The selection words every door takes, as the schema properties of an MCP tool or an HTTP body. */
function selectionProperties() {
    return {
        model: { type: 'string', description: 'An exact model, as the program names it. Give it or weight, not both.' },
        weight: { type: 'string', description: `How heavy a model to use: ${selection_1.WEIGHTS.join(', ')}. Picks the model of that weight inside the family. Default medium.` },
        family: { type: 'string', description: 'The family the weight is chosen in. Optional: a connector with one family uses it.' },
        effort: { type: 'string', description: `How hard the model thinks: ${selection_1.EFFORTS.join(', ')}. Mapped to the program's own level. Default normal. Give it or nativeEffort, not both.` },
        nativeEffort: { type: 'string', description: "The program's own level name (for example xhigh, max), when you want exactly that level." },
    };
}
/** The selection words in a command's usage line. */
exports.SELECTION_USAGE = `[--model m | --weight ${selection_1.WEIGHTS.join('|')}] [--family f] [--effort ${selection_1.EFFORTS.join('|')} | --native-effort <level>]`;
/** Reads and checks the selection words an MCP tool or HTTP body carries. Nothing given gives an empty request. */
function argSelection(args) {
    return (0, resolve_1.selectionFrom)(args);
}
/** `--model`, `--weight`, `--family`, `--effort` and `--native-effort` from a parsed command line. */
function flagSelection(flags) {
    const raw = {};
    for (const [flag, key] of [['model', 'model'], ['weight', 'weight'], ['family', 'family'], ['effort', 'effort'], ['native-effort', 'nativeEffort']]) {
        const v = flags[flag];
        if (v === undefined || v === false)
            continue;
        if (v === true)
            throw new Error(`--${flag} needs a value`);
        if (Array.isArray(v))
            throw new Error(`--${flag} was given more than once`);
        raw[key] = v;
    }
    return (0, resolve_1.selectionFrom)(raw);
}
exports.ENV_KEY_PATTERN = /^[A-Za-z_][A-Za-z0-9_]*$/;
function checkEnvKey(key) {
    if (!exports.ENV_KEY_PATTERN.test(key)) {
        throw new Error(`Bad environment variable name ${JSON.stringify(key)}: use letters, digits and _, not starting with a digit`);
    }
}
/** Reads an `env` object from an MCP or HTTP body: string values only, keys checked. Empty means "none". */
function parseEnvObject(value) {
    if (value === undefined || value === null)
        return undefined;
    if (typeof value !== 'object' || Array.isArray(value))
        throw new Error('env must be an object of KEY: "value" pairs');
    const out = {};
    for (const [key, v] of Object.entries(value)) {
        checkEnvKey(key);
        if (typeof v !== 'string')
            throw new Error(`env ${key} must be a string`);
        out[key] = v;
    }
    return Object.keys(out).length ? out : undefined;
}
/** Reads repeated `--env KEY=VALUE` flags. The value may itself contain `=`. */
function parseEnvPairs(pairs) {
    const out = {};
    for (const pair of pairs) {
        const at = pair.indexOf('=');
        if (at <= 0)
            throw new Error(`Bad --env ${JSON.stringify(pair.split('=')[0])}: use KEY=VALUE`);
        const key = pair.slice(0, at);
        checkEnvKey(key);
        out[key] = pair.slice(at + 1);
    }
    return Object.keys(out).length ? out : undefined;
}
/** `--env` flags from a parsed command line. */
function flagEnv(flags) {
    const v = flags.env;
    if (v === undefined)
        return undefined;
    if (v === true)
        throw new Error('--env needs a value: KEY=VALUE');
    return parseEnvPairs(Array.isArray(v) ? v : [String(v)]);
}
/** Reads a UTF-8 text file, dropping one leading byte-order mark. */
function readTextFile(file) {
    let text;
    try {
        text = fs.readFileSync(file, 'utf8');
    }
    catch (err) {
        throw new Error(`Cannot read ${file}: ${err.code === 'ENOENT' ? 'no such file' : err.message}`);
    }
    return text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
}
/**
 * The text of an input that can be given inline (`--prompt "..."`) or from a file (`--prompt-file path`).
 * Giving both is an error. Returns undefined when neither is given.
 */
function flagTextOrFile(flags, inlineKey, fileKey) {
    const inline = flags[inlineKey];
    const file = flags[fileKey];
    if (file !== undefined && file !== false) {
        if (typeof file !== 'string')
            throw new Error(`--${fileKey} needs a file path`);
        if (inline !== undefined && inline !== false)
            throw new Error(`Give either --${inlineKey} or --${fileKey}, not both`);
        return readTextFile(file);
    }
    return typeof inline === 'string' ? inline : undefined;
}
/**
 * Environment values an operator attached to a name, a member or a job are for the child process only. Every
 * answer a door gives (command output, HTTP body, MCP result) passes through this: wherever an `env` map of
 * strings appears, the keys are kept and each value is replaced with "[hidden]". Stored state keeps the values.
 */
function hideEnvValues(value) {
    const walk = (node) => {
        if (Array.isArray(node))
            return node.map(walk);
        if (!node || typeof node !== 'object')
            return node;
        const out = {};
        for (const [key, v] of Object.entries(node)) {
            if (key === 'env' && v && typeof v === 'object' && !Array.isArray(v)) {
                out[key] = Object.fromEntries(Object.keys(v).map((k) => [k, '[hidden]']));
            }
            else {
                out[key] = walk(v);
            }
        }
        return out;
    };
    return walk(value);
}
/** The access flags in a command's usage line. */
exports.ACCESS_USAGE = '[--toolless] [--not-isolated] [--sandbox read-only|workspace-write|danger-full-access] [--confinement os-sandbox|folder-only|none] [--auto-grant true|false] [--mcp-servers <json> | --mcp-servers-file <path>]';
/** The flag names `flagAccess` reads. A command that takes access controls lists these among its own. */
exports.ACCESS_FLAGS = ['toolless', 'isolated', 'not-isolated', 'sandbox', 'confinement', 'auto-grant', 'mcp-servers', 'mcp-servers-file'];
/**
 * The access controls from a parsed command line, in the shape every door's input has (see src/process/access.ts, which
 * checks them). `--auto-grant` takes the words true or false and nothing else; `--mcp-servers` takes the JSON object.
 */
function flagAccess(flags) {
    const out = {};
    const one = (key) => {
        const v = flags[key];
        if (v === undefined || v === false)
            return undefined;
        if (v === true)
            throw new registry_1.OperationError('invalid_input', `--${key} needs a value`);
        if (Array.isArray(v))
            throw new registry_1.OperationError('invalid_input', `--${key} was given more than once`);
        return v;
    };
    if (flags.toolless === true || flags.toolless === 'true')
        out.toolless = true;
    if (flags.isolated === 'false' || flags['not-isolated'] === true)
        out.isolated = false;
    const sandbox = one('sandbox');
    if (sandbox !== undefined)
        out.sandboxPolicy = sandbox;
    const confinement = one('confinement');
    if (confinement !== undefined)
        out.confinement = confinement;
    const grant = one('auto-grant');
    if (grant !== undefined) {
        if (grant !== 'true' && grant !== 'false')
            throw new registry_1.OperationError('invalid_input', '--auto-grant must be true or false');
        out.autoGrantPermissions = grant === 'true';
    }
    const inline = one('mcp-servers');
    const file = one('mcp-servers-file');
    if (inline !== undefined && file !== undefined)
        throw new registry_1.OperationError('invalid_input', 'Give either --mcp-servers or --mcp-servers-file, not both');
    const raw = inline ?? (file !== undefined ? readTextFile(file) : undefined);
    if (raw !== undefined) {
        try {
            out.mcpServers = JSON.parse(raw);
        }
        catch {
            throw new registry_1.OperationError('invalid_input', '--mcp-servers must be a JSON object of { name: { command, args, env } }');
        }
    }
    return out;
}
/**
 * Refuses a command flag the command does not define, with invalid_input naming it. `allowed` is the command's own flags;
 * `--json` is always allowed.
 */
function refuseUnknownFlags(flags, allowed, command) {
    for (const key of Object.keys(flags)) {
        if (key === 'json' || allowed.includes(key))
            continue;
        throw new registry_1.OperationError('invalid_input', `${command}: --${key} is not a known flag`);
    }
}
//# sourceMappingURL=inputs.js.map