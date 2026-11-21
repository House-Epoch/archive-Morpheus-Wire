"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.withContainedExecution = withContainedExecution;
exports.currentContainedExecution = currentContainedExecution;
const node_async_hooks_1 = require("node:async_hooks");
const storage = new node_async_hooks_1.AsyncLocalStorage();
function withContainedExecution(context, run) { return storage.run(context, run); }
function currentContainedExecution() { return storage.getStore(); }
//# sourceMappingURL=contained-context.js.map