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
var __exportStar = (this && this.__exportStar) || function(m, exports) {
    for (var p in m) if (p !== "default" && !Object.prototype.hasOwnProperty.call(exports, p)) __createBinding(exports, m, p);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.convertLegacyRecord = exports.refuseOldVariables = exports.assertNoOldVariables = exports.migrateLegacyState = void 0;
__exportStar(require("./types/interaction"), exports);
__exportStar(require("./providers/provider-contract"), exports);
__exportStar(require("./providers/claude"), exports);
__exportStar(require("./providers/codex"), exports);
__exportStar(require("./providers/agy"), exports);
__exportStar(require("./providers/grok"), exports);
__exportStar(require("./providers/kimi"), exports);
__exportStar(require("./providers/muse"), exports);
__exportStar(require("./builds/registry"), exports);
__exportStar(require("./media/media-manager"), exports);
__exportStar(require("./core/interaction-composer"), exports);
__exportStar(require("./core/conversational-session"), exports);
__exportStar(require("./core/turn-runner"), exports);
__exportStar(require("./maintenance/binary-locator"), exports);
__exportStar(require("./maintenance/browser-launcher"), exports);
__exportStar(require("./maintenance/maintenance-manager"), exports);
__exportStar(require("./process/process-supervisor"), exports);
__exportStar(require("./server/bridge-server"), exports);
__exportStar(require("./operators/session-store"), exports);
__exportStar(require("./operators/cli-operator"), exports);
__exportStar(require("./operators/mcp-server"), exports);
__exportStar(require("./workspace/workspace-trust"), exports);
__exportStar(require("./hub/communication-hub"), exports);
__exportStar(require("./hub/programmable-handler"), exports);
__exportStar(require("./router"), exports);
__exportStar(require("./scheduler/worker-pool"), exports);
__exportStar(require("./process/isolation"), exports);
__exportStar(require("./surface"), exports);
__exportStar(require("./jobs/job-manager"), exports);
__exportStar(require("./jobs/job-surface"), exports);
__exportStar(require("./rooms/room-manager"), exports);
__exportStar(require("./rooms/room-surface"), exports);
__exportStar(require("./extensions/extension-loader"), exports);
__exportStar(require("./extensions/conformance"), exports);
__exportStar(require("./extensions/scaffold"), exports);
__exportStar(require("./extensions/extension-surface"), exports);
__exportStar(require("./names/name-directory"), exports);
__exportStar(require("./names/name-surface"), exports);
__exportStar(require("./models/model-catalog"), exports);
__exportStar(require("./models/model-surface"), exports);
__exportStar(require("./guide"), exports);
var legacy_name_1 = require("./migration/legacy-name");
Object.defineProperty(exports, "migrateLegacyState", { enumerable: true, get: function () { return legacy_name_1.migrateLegacyState; } });
Object.defineProperty(exports, "assertNoOldVariables", { enumerable: true, get: function () { return legacy_name_1.assertNoOldVariables; } });
Object.defineProperty(exports, "refuseOldVariables", { enumerable: true, get: function () { return legacy_name_1.refuseOldVariables; } });
Object.defineProperty(exports, "convertLegacyRecord", { enumerable: true, get: function () { return legacy_name_1.convertLegacyRecord; } });
__exportStar(require("./connectors/knowledge"), exports);
__exportStar(require("./connectors/health"), exports);
__exportStar(require("./connectors/controller"), exports);
__exportStar(require("./connectors/runtime"), exports);
__exportStar(require("./connectors/connector-surface"), exports);
/** Optional Windows connector host; importing it does not install an OS service. */
__exportStar(require("./connectors/host"), exports);
//# sourceMappingURL=index.js.map