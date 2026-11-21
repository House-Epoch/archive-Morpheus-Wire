import type { ProviderModel } from '../providers/provider-contract';
import { ResolutionReceipt } from './selection';
import { ConnectorProfile, EffortBinding } from './profiles';
export declare const SELECTION_CONTRACT = 1;
/**
 * What a caller asks for, in the owner's words. `effort` is low|normal|high and `weight` is light|medium|heavy;
 * `nativeEffort` is a program's own level name; `model` is an exact model. Values are strings here because they arrive
 * from untyped doors: the resolver checks every one.
 */
export interface SelectionRequest {
    model?: string;
    family?: string;
    weight?: string;
    effort?: string;
    nativeEffort?: string;
}
export declare const SELECTION_FIELDS: readonly ["model", "family", "weight", "effort", "nativeEffort"];
export interface SelectionLayers {
    /** Arguments of this call, highest precedence */
    call?: SelectionRequest;
    /** An operation preset */
    preset?: SelectionRequest;
    /** A saved name */
    savedName?: SelectionRequest;
}
export type ResolvedBinding = EffortBinding | 'omitted';
/** The receipt every result carries: what was asked, what was resolved, any collapse, whether the level could be applied. */
export interface SelectionReceipt extends Omit<ResolutionReceipt, 'requested' | 'resolved'> {
    selectionContract: 1;
    connector: string;
    /** The merged request, defaults included */
    requested: SelectionRequest;
    /** The fields that were filled by the connector's defaults, not asked for */
    defaulted: string[];
    resolved: {
        model: string | null;
        logicalModel?: string;
        effort: string | null;
        effortOmitted: boolean;
    };
    collapse: {
        weight: boolean;
        effort: boolean;
    };
    effort: {
        binding: ResolvedBinding;
        /** True when the level reaches the program on this run */
        applied: boolean;
        /** The program's own level the request maps to (set even when it is not applied) */
        mapped: string | null;
        note?: string;
    };
}
export interface Resolution {
    /** The program's own model id to launch; undefined only when nothing chose a model (a connector without a profile, no exact model) */
    model?: string;
    effort: {
        native?: string;
        binding: ResolvedBinding;
    };
    receipt: SelectionReceipt;
}
export interface ResolveInput {
    connector: string;
    layers: SelectionLayers;
    /** The program's own live model list, read only for a connector whose levels come from it */
    catalog?: ProviderModel[];
    profiles?: Readonly<Record<string, ConnectorProfile>>;
}
/**
 * Reads the five selection words from one door's input (command flags, HTTP or MCP arguments, library fields) and checks
 * them. Refused with `invalid_input`: a value of the wrong kind, an effort word outside low|normal|high (the message names
 * `nativeEffort`), a weight word outside light|medium|heavy, `model` together with `weight`, `effort` together with `nativeEffort`.
 */
export declare function selectionFrom(input: Record<string, unknown> | undefined, where?: string): SelectionRequest;
/** True when the request names nothing at all. */
export declare function selectionIsEmpty(req: SelectionRequest | undefined): boolean;
/**
 * Resolves through the router when it has the resolver (it adds the live model list); a stand-in router without one gets the
 * same pure resolver with the owner-decided levels.
 */
export declare function resolveVia(router: {
    resolveSelection?: (provider: string, layers: SelectionLayers) => Promise<Resolution>;
}, provider: string, layers: SelectionLayers): Promise<Resolution>;
/**
 * Turns the owner's words into the program's own model id and level.
 * Precedence per field: call arguments, operation preset, saved name, connector defaults (medium weight, normal effort).
 */
export declare function resolveSelection(input: ResolveInput): Resolution;
//# sourceMappingURL=resolve.d.ts.map