/**
 * Access controls: the one list of what a request can say about how much its agent may do, and the one function that
 * copies them from any door's input into a build.
 *
 * A door (command, HTTP, MCP, library) that starts work reads these fields from its input with `accessFrom`, which checks
 * them and refuses a wrong type, an unknown level or a contradiction with `invalid_input`. It never coerces ("false" as
 * a string is refused, not read as true). A request that names none of them gives an empty object, and a build without
 * them is launched exactly as before ("no access control named").
 *
 * The same module decides, for a build that is about to launch, whether permission prompts may be bypassed
 * (`bypassAllowed`) and describes what is in force (`describeAccess`, the `access` receipt).
 */
import type { CallingBuild, ConfinementKind, SandboxPolicy } from '../types/interaction';
import type { AccessFields } from './access-schema';
export { ACCESS_FIELDS, ACCESS_SCHEMA, accessProperties } from './access-schema';
export type { AccessField, AccessFields } from './access-schema';
/** A level or confinement that holds the agent to less than everything. */
export declare function namesRestriction(f: {
    sandboxPolicy?: SandboxPolicy;
    confinement?: ConfinementKind;
}): boolean;
/**
 * Reads the access controls from a door's input, after checking them. Only the fields the input names are returned.
 * Refused with invalid_input: a wrong type, a level that does not exist, `autoGrantPermissions: true` together with a
 * restriction, and MCP servers on a toolless request.
 */
export declare function accessFrom(input: object | undefined, at?: string): Partial<AccessFields>;
/**
 * The build with the access controls of `input` applied. Fields the input does not name are left as the build has them,
 * except that a request which names a restriction and says nothing about permission prompts gets
 * `autoGrantPermissions: false`, so a preset or door default of "grant" never rides along with it.
 */
export declare function withAccess<B extends CallingBuild>(build: B, input: object | undefined, at?: string): B;
/**
 * True when the build asks for less than full access in the way a caller asks for it: read-only, or a confinement of
 * os-sandbox or folder-only, or workspace-write without an explicit grant. (A room member that was let in with tools
 * carries workspace-write together with an explicit grant; that is the room's documented tools mode and keeps its grant.
 * A door never produces that pair: it is refused as contradictory.)
 */
export declare function isRestricted(build: Pick<CallingBuild, 'sandboxPolicy' | 'confinement' | 'autoGrantPermissions'>): boolean;
/**
 * Whether a driver may skip the tool's permission prompts for this build. The default (nothing named) skips them; a
 * restricted build never does, whatever `autoGrantPermissions` says.
 */
export declare function bypassAllowed(build: Pick<CallingBuild, 'sandboxPolicy' | 'confinement' | 'autoGrantPermissions'>): boolean;
/** How a driver holds a level. 'driver-switch' = the tool's own switch; 'working-folder' = only started in the folder; 'not-enforced'. */
export type Enforcement = 'driver-switch' | 'working-folder' | 'not-enforced';
/** What the driver can say about itself, as far as access goes. */
export interface AccessDriver {
    provider?: string;
    confinement?: ConfinementKind;
}
/** The `access` receipt carried beside the `selection` receipt on every result. Never holds a command or an environment value. */
export interface AccessReceipt {
    /** What the request named; null where it named nothing */
    requested: {
        sandboxPolicy: SandboxPolicy | null;
        confinement: ConfinementKind | null;
    };
    /** The level in force: the requested one, or what the launch gives when none was named */
    inForce: SandboxPolicy;
    enforcement: Enforcement;
    /** true = the tool's permission prompts were skipped */
    permissionsBypassed: boolean;
    /** The names of the MCP servers loaded (never their commands or environment) */
    mcpServers: string[];
}
/** Whether the driver can enforce `level` for this build exactly (read-only needs a switch of its own, or a held toolless). */
export declare function enforcementOf(driver: AccessDriver, level: SandboxPolicy, build: Pick<CallingBuild, 'toolless'>, supportsToolless: boolean): Enforcement;
/** The receipt of what is in force for a build on a driver. A build that names nothing gets the receipt of the launch it will have. */
export declare function describeAccess(build: CallingBuild, driver: AccessDriver, supportsToolless: boolean): AccessReceipt;
/**
 * What identifies the access of a request, for a retry key's digest: every named control, with each MCP server reduced to
 * its command, arguments and environment key names (a value is never written into a stored receipt). `toolless` is left
 * out because the call's digest already carries it. A request that names no control gives an empty object, so a receipt
 * written before access existed still matches it.
 */
export declare function accessDigest(input: object | undefined): Record<string, unknown>;
//# sourceMappingURL=access.d.ts.map