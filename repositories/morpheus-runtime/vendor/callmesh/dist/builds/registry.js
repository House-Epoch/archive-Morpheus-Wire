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
exports.CallingBuildRegistry = void 0;
const fs = __importStar(require("fs"));
const DEFAULT_PROVIDER_BUILDS = [
    {
        id: 'claude:single',
        provider: 'claude',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'claude:chat',
        provider: 'claude',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
    {
        id: 'codex:single',
        provider: 'codex',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'codex:chat',
        provider: 'codex',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
    {
        id: 'agy:single',
        provider: 'agy',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'agy:chat',
        provider: 'agy',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
    {
        id: 'grok:single',
        provider: 'grok',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'grok:chat',
        provider: 'grok',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
    {
        id: 'kimi:single',
        provider: 'kimi',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'kimi:chat',
        provider: 'kimi',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
    {
        id: 'muse:single',
        provider: 'muse',
        mode: 'single-call',
        autoGrantPermissions: true,
    },
    {
        id: 'muse:chat',
        provider: 'muse',
        mode: 'conversational',
        autoGrantPermissions: true,
    },
];
class CallingBuildRegistry {
    builds = new Map();
    constructor(registerDefaults = true) {
        if (registerDefaults) {
            for (const preset of DEFAULT_PROVIDER_BUILDS) {
                this.builds.set(preset.id, { ...preset });
            }
        }
    }
    register(build) {
        this.builds.set(build.id, { ...build });
        return build;
    }
    get(idOrBuild) {
        if (typeof idOrBuild !== 'string') {
            return idOrBuild;
        }
        const found = this.builds.get(idOrBuild);
        if (!found) {
            throw new Error(`CallingBuild '${idOrBuild}' is not registered. Available builds: ${Array.from(this.builds.keys()).join(', ')}`);
        }
        return { ...found };
    }
    has(id) {
        return this.builds.has(id);
    }
    list(provider) {
        const all = Array.from(this.builds.values());
        return provider ? all.filter((b) => b.provider === provider) : all;
    }
    loadFromFile(filePath) {
        const raw = fs.readFileSync(filePath, 'utf8');
        const parsed = JSON.parse(raw);
        const items = Array.isArray(parsed) ? parsed : parsed.builds || [];
        for (const item of items) {
            this.register(item);
        }
        return items;
    }
}
exports.CallingBuildRegistry = CallingBuildRegistry;
//# sourceMappingURL=registry.js.map