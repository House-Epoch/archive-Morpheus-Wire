"use strict";
// Pure selection rules: effort, weight, model choice, merging of settings layers and the resolution receipt.
// No file access, no clock, no environment variables, no imports from the rest of the engine.
// Specification: MODEL-ROUTING-RFC.md, sections "Deterministic effort rule" and "Deterministic model and argument resolution".
Object.defineProperty(exports, "__esModule", { value: true });
exports.WEIGHTS = exports.DISABLED_LEVELS = exports.EFFORTS = void 0;
exports.eligibleLevels = eligibleLevels;
exports.resolveEffort = resolveEffort;
exports.singletonWeightMap = singletonWeightMap;
exports.resolveWeight = resolveWeight;
exports.chooseModel = chooseModel;
exports.mergeSelection = mergeSelection;
exports.resolutionReceipt = resolutionReceipt;
exports.EFFORTS = ['low', 'normal', 'high'];
exports.DISABLED_LEVELS = ['none', 'off', 'auto', 'automatic', 'disabled'];
exports.WEIGHTS = ['light', 'medium', 'heavy'];
function noEmpty(value, label) {
    if (value === '')
        throw new Error(`${label} must not be empty`);
}
function requireEffort(value) {
    if (!exports.EFFORTS.includes(value)) {
        throw new Error(`effort must be low, normal or high, got "${String(value)}"`);
    }
}
function requireWeight(value) {
    if (!exports.WEIGHTS.includes(value)) {
        throw new Error(`weight must be light, medium or heavy, got "${String(value)}"`);
    }
}
// ---- A. Effort ----
function eligibleLevels(levels) {
    const seen = new Set();
    const out = [];
    for (const level of levels) {
        noEmpty(level, 'reasoning level');
        const key = level.toLowerCase();
        if (seen.has(key))
            throw new Error(`duplicate reasoning level "${level}"`);
        seen.add(key);
        if (!exports.DISABLED_LEVELS.includes(key))
            out.push(level);
    }
    return out;
}
function resolveEffort(support, choice) {
    requireEffort(choice);
    if (support.kind === 'unknown') {
        throw new Error('effort capability unknown for this model; this is not the same as unsupported');
    }
    if (support.kind === 'unsupported')
        return { omitted: true, collapsed: true };
    const eligible = eligibleLevels(support.levels);
    const n = eligible.length;
    if (n === 0)
        return { omitted: true, collapsed: true };
    const indexFor = (c) => {
        if (c === 'low')
            return 0;
        if (c === 'normal')
            return Math.min(1, n - 1);
        return n > 3 ? n - 2 : n - 1;
    };
    const distinct = new Set(exports.EFFORTS.map(indexFor)).size;
    return {
        native: eligible[indexFor(choice)],
        omitted: false,
        collapsed: distinct < exports.EFFORTS.length,
    };
}
// ---- B. Weight ----
function singletonWeightMap(modelId) {
    noEmpty(modelId, 'model id');
    return { light: modelId, medium: modelId, heavy: modelId };
}
function resolveWeight(map, weight) {
    if (map === undefined)
        throw new Error(`no weight map for this family; cannot use weight "${String(weight)}"`);
    requireWeight(weight);
    for (const w of exports.WEIGHTS) {
        const id = map[w];
        if (typeof id !== 'string' || id === '')
            throw new Error(`incomplete weight map: ${w} has no model`);
    }
    return map[weight];
}
// ---- C. Model choice ----
function chooseModel(input) {
    noEmpty(input.model, 'model');
    noEmpty(input.family, 'family');
    noEmpty(input.weight, 'weight');
    if (input.model !== undefined && input.weight !== undefined) {
        throw new Error('model and weight were both given; give one or the other');
    }
    if (input.model !== undefined)
        return { kind: 'exact', model: input.model };
    if (input.weight !== undefined) {
        requireWeight(input.weight);
        if (input.family === undefined)
            throw new Error('weight needs a family (for example gpt) to pick a model');
        return { kind: 'weight', family: input.family, weight: input.weight };
    }
    return undefined;
}
// ---- D. Merging settings from several layers ----
function validateLayer(layer) {
    noEmpty(layer.model, 'model');
    noEmpty(layer.family, 'family');
    noEmpty(layer.weight, 'weight');
    noEmpty(layer.effort, 'effort');
    if (layer.model !== undefined && layer.weight !== undefined) {
        throw new Error('model and weight were both given in one layer; give one or the other');
    }
    if (layer.weight !== undefined)
        requireWeight(layer.weight);
    if (layer.effort !== undefined)
        requireEffort(layer.effort);
}
function firstDefined(layers, key) {
    for (const layer of layers) {
        if (layer[key] !== undefined)
            return layer[key];
    }
    return undefined;
}
function mergeSelection(layers) {
    const ordered = [layers.call, layers.preset, layers.savedName, layers.connectorDefaults].filter((layer) => layer !== undefined);
    for (const layer of ordered)
        validateLayer(layer);
    const family = firstDefined(ordered, 'family');
    const effort = firstDefined(ordered, 'effort');
    // Walk highest first. The first layer that defines model or weight decides the kind of choice.
    // A weight that has no family in any layer is refused, never dropped in favour of an inherited model.
    const out = {};
    let decided = false;
    for (let i = 0; i < ordered.length && !decided; i++) {
        const layer = ordered[i];
        if (layer.model !== undefined) {
            out.model = layer.model;
            decided = true;
        }
        else if (layer.weight !== undefined) {
            if (family === undefined)
                throw new Error('weight needs a family (for example gpt) to pick a model');
            out.weight = layer.weight;
            decided = true;
        }
    }
    if (!decided)
        out.weight = 'medium';
    if (family !== undefined)
        out.family = family;
    out.effort = effort ?? 'normal';
    return out;
}
// ---- E. Resolution receipt ----
function resolutionReceipt(requested, resolvedModel, effort, mappingRevision) {
    noEmpty(resolvedModel, 'resolved model');
    noEmpty(mappingRevision, 'mapping revision');
    return {
        requested: { ...requested },
        resolved: {
            model: resolvedModel,
            effort: effort.native ?? null,
            effortOmitted: effort.omitted,
        },
        collapsed: effort.collapsed,
        mappingRevision,
    };
}
//# sourceMappingURL=selection.js.map