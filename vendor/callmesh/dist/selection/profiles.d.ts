import type { WeightMap } from './selection';
/** Changes whenever any entry below changes; every receipt carries it. */
export declare const MAPPING_REVISION = "selection-profiles-2026-11-15.1";
/**
 * How a chosen level reaches the program:
 *  - option: a command-line option of the program (claude `--effort`, muse `--reasoning-effort`)
 *  - config: a configuration override on the command line (codex `-c model_reasoning_effort=...`)
 *  - variant: the level is part of the model id (antigravity `<model>-<level>`)
 *  - not_settable: the program has no per-run setting (kimi); the level is resolved and reported, never applied
 */
export type EffortBinding = 'option' | 'config' | 'variant' | 'not_settable';
export interface ConnectorProfile {
    connector: string;
    /** The one family this connector offers; `family` defaults to it */
    family: string;
    /** Logical model ids for light, medium and heavy */
    weights: WeightMap;
    /** When set, only these logical models are offered; any other model is refused, even by exact name */
    offered?: readonly string[];
    levels: {
        /** Per model, lowest level first. Used when the program's own catalog has none (or does not count) for the model */
        byModel?: Readonly<Record<string, readonly string[]>>;
        /** Levels of every model without an entry in `byModel` */
        default?: readonly string[];
        /** True when the live catalog (`codex debug models`) is the first source of a model's levels */
        fromCatalog?: boolean;
    };
    binding: EffortBinding;
}
export declare const PROFILES: Readonly<Record<string, ConnectorProfile>>;
/** Connectors the owner has set aside: a weight or a normalized effort is refused with this reason; an exact model and a native level still work. */
export declare const NO_PROFILE_REASONS: Readonly<Record<string, string>>;
/** The variant id of an antigravity model at a level. */
export declare function variantId(logicalModel: string, level: string): string;
/** Splits an antigravity variant id into its logical model and level, or undefined when it is not a variant the profile lists. */
export declare function parseVariant(profile: ConnectorProfile, id: string): {
    logical: string;
    level: string;
} | undefined;
//# sourceMappingURL=profiles.d.ts.map