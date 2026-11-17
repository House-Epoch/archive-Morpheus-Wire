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
exports.defaultStateRoot = defaultStateRoot;
const os = __importStar(require("os"));
const path = __importStar(require("path"));
/**
 * Where the engine keeps its saved state: CALLMESH_STATE_DIR when it is set, else `~/.callmesh`.
 *
 * Under a test (the test runner's own marker is present, or CALLMESH_FORBID_DEFAULT_STATE=1) reaching the default folder is a
 * mistake, never a choice: it is the real user profile. This throws instead, so a test that forgot to give its engine a state
 * folder fails loudly rather than writing into somebody's saved state.
 */
function defaultStateRoot() {
    const explicit = process.env.CALLMESH_STATE_DIR;
    if (explicit)
        return explicit;
    if (process.env.NODE_TEST_CONTEXT || process.env.CALLMESH_FORBID_DEFAULT_STATE === '1') {
        throw new Error('The default state folder was reached under test: no state folder was given. Set CALLMESH_STATE_DIR (the test setup does, in src/tests/clean-env.ts) or pass a state folder to the engine; a test must never use ~/.callmesh.');
    }
    return path.join(os.homedir(), '.callmesh');
}
//# sourceMappingURL=state-root.js.map