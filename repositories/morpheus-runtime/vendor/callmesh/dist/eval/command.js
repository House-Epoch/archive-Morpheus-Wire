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
exports.EVAL_HELP = void 0;
exports.runEvalCommand = runEvalCommand;
const cases_1 = require("./cases");
const runner_1 = require("./runner");
exports.EVAL_HELP = `Engine eval (keyless, no model, no network):
  callmesh eval [--up-to-step <1-8>] [--only E8,E14] [--runs <n>] [--json]   Run the keyless cases; exit 1 on any failure
  callmesh eval --live [--json]                                         Run E10, the live case (real agent CLIs, signed in)`;
function str(v) {
    return typeof v === 'string' ? v : undefined;
}
/** `callmesh eval`: prints one line per case (pass/fail and wall time) and returns the process exit code. */
async function runEvalCommand(flags, print = (l) => console.log(l)) {
    const json = flags.json === true;
    if (flags.live === true) {
        const { runLive } = await Promise.resolve().then(() => __importStar(require('./live')));
        return runLive({ json, print, flags });
    }
    const upTo = str(flags['up-to-step']);
    const upToStep = upTo !== undefined ? Number(upTo) : undefined;
    if (upToStep !== undefined && (!Number.isInteger(upToStep) || upToStep < 1 || upToStep > 8)) {
        throw new Error('--up-to-step must be a whole number from 1 to 8');
    }
    const only = str(flags.only)?.split(',').map((s) => s.trim()).filter(Boolean);
    const runs = str(flags.runs) !== undefined ? Number(flags.runs) : 1;
    if (!Number.isInteger(runs) || runs < 1 || runs > 10)
        throw new Error('--runs must be a whole number from 1 to 10');
    const cases = (0, runner_1.selectCases)(cases_1.KEYLESS_CASES, { upToStep, only });
    if (!cases.length)
        throw new Error('no case matches');
    const all = [];
    for (let i = 0; i < runs; i++) {
        if (runs > 1 && !json)
            print(`--- run ${i + 1} of ${runs}`);
        const run = await (0, runner_1.runCases)(cases, { onResult: json ? undefined : (r) => print((0, runner_1.formatCaseLine)(r)) });
        all.push(run);
        if (!json)
            print((0, runner_1.formatSummary)(run));
    }
    if (json)
        print(JSON.stringify(runs === 1 ? all[0] : { runs: all }, null, 2));
    return all.every((r) => r.passed && r.totalMs <= 15_000) ? 0 : 1;
}
//# sourceMappingURL=command.js.map