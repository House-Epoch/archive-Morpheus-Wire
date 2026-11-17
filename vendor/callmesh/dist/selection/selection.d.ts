export type Effort = 'low' | 'normal' | 'high';
export declare const EFFORTS: readonly Effort[];
/** The model's reasoning levels, already ordered lowest first. `unsupported` means known to have no effort setting; `unknown` means nobody knows. */
export type EffortSupport = {
    kind: 'levels';
    levels: string[];
} | {
    kind: 'unsupported';
} | {
    kind: 'unknown';
};
export declare const DISABLED_LEVELS: string[];
export type EffortResolution = {
    native?: string;
    omitted: boolean;
    collapsed: boolean;
};
export type Weight = 'light' | 'medium' | 'heavy';
export declare const WEIGHTS: readonly Weight[];
export type WeightMap = {
    light: string;
    medium: string;
    heavy: string;
};
export type ModelChoice = {
    kind: 'exact';
    model: string;
} | {
    kind: 'weight';
    family: string;
    weight: Weight;
};
export type SelectionLayer = {
    model?: string;
    family?: string;
    weight?: Weight;
    effort?: Effort;
};
export type ResolutionReceipt = {
    requested: SelectionLayer;
    resolved: {
        model: string;
        effort: string | null;
        effortOmitted: boolean;
    };
    collapsed: boolean;
    mappingRevision: string;
};
export declare function eligibleLevels(levels: string[]): string[];
export declare function resolveEffort(support: EffortSupport, choice: Effort): EffortResolution;
export declare function singletonWeightMap(modelId: string): WeightMap;
export declare function resolveWeight(map: WeightMap | undefined, weight: Weight): string;
export declare function chooseModel(input: {
    model?: string;
    family?: string;
    weight?: Weight;
}): ModelChoice | undefined;
export declare function mergeSelection(layers: {
    call?: SelectionLayer;
    preset?: SelectionLayer;
    savedName?: SelectionLayer;
    connectorDefaults?: SelectionLayer;
}): SelectionLayer;
export declare function resolutionReceipt(requested: SelectionLayer, resolvedModel: string, effort: EffortResolution, mappingRevision: string): ResolutionReceipt;
//# sourceMappingURL=selection.d.ts.map