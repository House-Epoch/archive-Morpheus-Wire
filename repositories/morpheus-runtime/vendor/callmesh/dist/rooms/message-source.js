"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.withMessageInterface = withMessageInterface;
exports.currentMessageInterface = currentMessageInterface;
const node_async_hooks_1 = require("node:async_hooks");
const sources = new node_async_hooks_1.AsyncLocalStorage();
function withMessageInterface(source, run) { return sources.run(source, run); }
function currentMessageInterface() { return sources.getStore() ?? 'library'; }
//# sourceMappingURL=message-source.js.map