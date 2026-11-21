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
exports.e08 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const room_supervisor_1 = require("../../rooms/room-supervisor");
/**
 * E8 (step 1, claret:P1): the engine knows no deployment's names and embeds no model.
 *  - 0 matches in src/ (src/tests excluded) for the deployment vocabulary below, case-insensitive
 *  - 0 imports of the vendor SDK in src/, and package.json does not depend on it
 *  - the default principal list is empty (or gone)
 *  - offline MemberCaps clamping and the 5-repeat spiral check still work
 * The words are assembled from parts so this file never matches itself.
 */
const WORDS = [['lu', 'na'], ['por', 'tal'], ['drop', 'box'], ['mao', 'mao'], ['con', 'cierge']].map((p) => p.join(''));
const VOCAB = new RegExp(`(${WORDS.join('|')}|\\b${['n', 'ik'].join('')}\\b)`, 'i');
const SDK = ['@anthropic-ai', 'sdk'].join('/');
function walk(dir, skip, out = []) {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, e.name);
        if (e.isDirectory()) {
            if (path.resolve(p) !== path.resolve(skip))
                walk(p, skip, out);
        }
        else
            out.push(p);
    }
    return out;
}
exports.e08 = {
    id: 'E8',
    step: 1,
    title: 'no deployment vocabulary, no embedded model SDK, empty default principals, offline caps + spiral',
    async run(ctx) {
        const src = path.join(ctx.root, 'src');
        (0, harness_1.check)(fs.existsSync(src), `source folder not found at ${src} (run from a checkout)`);
        const hits = [];
        const sdkHits = [];
        for (const file of walk(src, path.join(src, 'tests'))) {
            const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/);
            lines.forEach((line, i) => {
                const rel = `${path.relative(ctx.root, file).replace(/\\/g, '/')}:${i + 1}`;
                if (VOCAB.test(line))
                    hits.push(rel);
                if (line.includes(SDK))
                    sdkHits.push(rel);
            });
        }
        const problems = [];
        if (hits.length)
            problems.push(`${hits.length} vocabulary match(es), first: ${hits.slice(0, 5).join(', ')}`);
        if (sdkHits.length)
            problems.push(`${sdkHits.length} model SDK reference(s): ${sdkHits.slice(0, 3).join(', ')}`);
        const pkg = JSON.parse(fs.readFileSync(path.join(ctx.root, 'package.json'), 'utf8'));
        if ((pkg.dependencies && pkg.dependencies[SDK]) || (pkg.devDependencies && pkg.devDependencies[SDK])) {
            problems.push('package.json still depends on the model SDK');
        }
        const rm = require('../../rooms/room-manager');
        const principals = rm.DEFAULT_PRINCIPALS;
        if (principals !== undefined && (!Array.isArray(principals) || principals.length !== 0)) {
            problems.push(`DEFAULT_PRINCIPALS is ${JSON.stringify(principals)}, expected []`);
        }
        // offline guards stay: numeric caps and the plain spiral check
        const caps = (0, room_supervisor_1.clampCaps)({ ...(0, room_supervisor_1.parseCaps)('turns=999'), tries: 0 });
        if (caps.turns !== room_supervisor_1.DEFAULT_MAX_CAPS.turns || caps.tries !== 1)
            problems.push(`clampCaps gave ${JSON.stringify(caps)}`);
        const doing = (t) => ({ kind: 'doing', text: t });
        if ((0, room_supervisor_1.detectSpiral)([1, 2, 3, 4, 5].map(() => doing('read a.ts'))) !== 'read a.ts')
            problems.push('detectSpiral missed 5 repeats');
        if ((0, room_supervisor_1.detectSpiral)([1, 2, 3, 4].map(() => doing('read a.ts'))) !== undefined)
            problems.push('detectSpiral fired on 4 repeats');
        (0, harness_1.check)(problems.length === 0, problems.join('; '));
        return 'clean';
    },
};
//# sourceMappingURL=e08-vocabulary.js.map