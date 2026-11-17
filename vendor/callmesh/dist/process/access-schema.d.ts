/**
 * The list of access controls and the schema of each. Kept apart from access.ts so the operation registry can name them
 * without importing the code that checks them.
 */
import type { CallingBuild } from '../types/interaction';
import type { OpSchema } from '../ops/registry';
/** Every access control a request can carry. One list: a new control is added here and nowhere else. */
export declare const ACCESS_FIELDS: readonly ["toolless", "isolated", "sandboxPolicy", "confinement", "autoGrantPermissions", "mcpServers"];
export type AccessField = (typeof ACCESS_FIELDS)[number];
export type AccessFields = Pick<CallingBuild, AccessField>;
/** The input schema of each access control: used to check them, and to list them on an MCP tool or in a door's schema. */
export declare const ACCESS_SCHEMA: Record<AccessField, OpSchema>;
/** The access controls as the properties of an MCP tool, an HTTP body or a door's input schema. */
export declare function accessProperties(): Record<string, OpSchema>;
//# sourceMappingURL=access-schema.d.ts.map