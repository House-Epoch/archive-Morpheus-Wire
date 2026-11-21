"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ACCESS_SCHEMA = exports.ACCESS_FIELDS = void 0;
exports.accessProperties = accessProperties;
const confinement_1 = require("./confinement");
/** Every access control a request can carry. One list: a new control is added here and nowhere else. */
exports.ACCESS_FIELDS = ['toolless', 'isolated', 'sandboxPolicy', 'confinement', 'autoGrantPermissions', 'mcpServers'];
/** The input schema of each access control: used to check them, and to list them on an MCP tool or in a door's schema. */
exports.ACCESS_SCHEMA = {
    toolless: { type: 'boolean', description: 'true = text only: every tool is removed.' },
    isolated: { type: 'boolean', description: "false = run with the tool's own setup. Default: isolated." },
    sandboxPolicy: {
        type: 'string',
        enum: [...confinement_1.SANDBOX_POLICIES],
        description: 'What the agent may change. A level the driver cannot hold is refused, never widened.',
    },
    confinement: {
        type: 'string',
        enum: [...confinement_1.CONFINEMENT_KINDS],
        description: 'The least confinement the driver must declare.',
    },
    autoGrantPermissions: {
        type: 'boolean',
        description: "false = never skip the tool's permission prompts. true with a restriction is refused.",
    },
    mcpServers: {
        type: 'object',
        description: 'MCP servers to load, as { name: { command, args, env } }.',
        additionalProperties: {
            type: 'object',
            required: ['command'],
            properties: {
                command: { type: 'string', minLength: 1 },
                args: { type: 'array', items: { type: 'string' } },
                env: { type: 'object', additionalProperties: { type: 'string' } },
            },
        },
    },
};
/** The access controls as the properties of an MCP tool, an HTTP body or a door's input schema. */
function accessProperties() {
    return Object.fromEntries(exports.ACCESS_FIELDS.map((f) => [f, { ...exports.ACCESS_SCHEMA[f] }]));
}
//# sourceMappingURL=access-schema.js.map