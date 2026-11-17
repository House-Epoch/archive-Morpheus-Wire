/**
 * The versioned schema a driver must fit before it can be registered on a router. One place, used by every
 * registration (built-in, extension, direct call) and by the extension conformance check.
 *
 * Version 1 covers: the provider id and display name, the nine function members plus deliveryLimit, the optional
 * `listModels` function, and the capability fields below with their declared types. A data field that is not in
 * this schema is refused (names that start with an underscore are private driver state, not capabilities).
 */
/** Raise this number when a field is added to or removed from the schema; extension manifests declare it. */
export declare const DRIVER_SCHEMA_VERSION = 1;
/** A provider id: lower-case letters, digits and dashes, 2 to 32 characters, starting with a letter. */
export declare const PROVIDER_ID_PATTERN: RegExp;
export declare const CONFINEMENT_VALUES: readonly ["os-sandbox", "folder-only", "none"];
export declare const PROMPT_ROUTES: readonly ["argv", "file", "stdin"];
export declare const FUNCTION_MEMBERS: readonly ["discover", "install", "update", "checkAuth", "loginWithBrowser", "buildSingleCallCommand", "buildConversationalTurnCommand", "executeSingleCall", "createSession"];
export type CapabilityType = 'boolean' | 'string[]' | {
    enum: readonly string[];
};
/** Every capability field a driver may carry as data, with the type its value must have. All are optional. */
export declare const CAPABILITY_SCHEMA: Readonly<Record<string, CapabilityType>>;
/** Why `value` does not fit `type`, or undefined when it does. */
export declare function capabilityTypeProblem(name: string, type: CapabilityType, value: unknown): string | undefined;
/**
 * Lists everything wrong with a driver object against schema version 1. An empty list means every member is present
 * with the right type, the id and display name are valid, every capability has its declared type and no unknown data
 * field is present. Calls `deliveryLimit()` once; never starts a process.
 */
export declare function driverContractProblems(driver: unknown): string[];
//# sourceMappingURL=driver-schema.d.ts.map