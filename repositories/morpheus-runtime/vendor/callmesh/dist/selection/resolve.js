"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.SELECTION_FIELDS = exports.SELECTION_CONTRACT = void 0;
exports.selectionFrom = selectionFrom;
exports.selectionIsEmpty = selectionIsEmpty;
exports.resolveVia = resolveVia;
exports.resolveSelection = resolveSelection;
// The one resolver. Every door (command, HTTP, MCP, library; calls, conversations, jobs, rooms, names, handoff, dispatch)
// hands it the words the owner chose and gets back the program's own model id and level, with a receipt.
// The pure rules are in selection.ts, the data in profiles.ts; nothing here decides a ranking by itself.
const registry_1 = require("../ops/registry");
const selection_1 = require("./selection");
const profiles_1 = require("./profiles");
exports.SELECTION_CONTRACT = 1;
exports.SELECTION_FIELDS = ['model', 'family', 'weight', 'effort', 'nativeEffort'];
const EFFORT_WORDS = ['low', 'normal', 'high'];
const WEIGHT_WORDS = ['light', 'medium', 'heavy'];
const NATIVE_LEVEL = /^[A-Za-z0-9][A-Za-z0-9._:+-]*$/;
function invalid(message) {
    return new registry_1.OperationError('invalid_input', message);
}
function text(value, label) {
    if (value === undefined || value === null)
        return undefined;
    if (typeof value !== 'string')
        throw invalid(`${label} must be a string`);
    if (value === '')
        throw invalid(`${label} must not be empty`);
    return value;
}
/**
 * Reads the five selection words from one door's input (command flags, HTTP or MCP arguments, library fields) and checks
 * them. Refused with `invalid_input`: a value of the wrong kind, an effort word outside low|normal|high (the message names
 * `nativeEffort`), a weight word outside light|medium|heavy, `model` together with `weight`, `effort` together with `nativeEffort`.
 */
function selectionFrom(input, where = 'selection') {
    const out = {};
    if (!input)
        return out;
    for (const key of exports.SELECTION_FIELDS) {
        const v = text(input[key], `${key}`);
        if (v !== undefined)
            out[key] = v;
    }
    if (out.effort !== undefined && !EFFORT_WORDS.includes(out.effort)) {
        throw invalid(`effort must be low, normal or high, got "${out.effort}". To ask for a program's own level name, use nativeEffort.`);
    }
    if (out.weight !== undefined && !WEIGHT_WORDS.includes(out.weight)) {
        throw invalid(`weight must be light, medium or heavy, got "${out.weight}".`);
    }
    if (out.nativeEffort !== undefined && !NATIVE_LEVEL.test(out.nativeEffort)) {
        throw invalid(`nativeEffort "${out.nativeEffort}" is not a level name (letters, digits and . _ : + - only)`);
    }
    if (out.model !== undefined && out.weight !== undefined) {
        throw invalid(`${where}: model and weight were both given; give one or the other`);
    }
    if (out.effort !== undefined && out.nativeEffort !== undefined) {
        throw invalid(`${where}: effort and nativeEffort were both given; give one or the other`);
    }
    return out;
}
/** True when the request names nothing at all. */
function selectionIsEmpty(req) {
    return !req || exports.SELECTION_FIELDS.every((k) => req[k] === undefined);
}
/**
 * Resolves through the router when it has the resolver (it adds the live model list); a stand-in router without one gets the
 * same pure resolver with the owner-decided levels.
 */
async function resolveVia(router, provider, layers) {
    return typeof router.resolveSelection === 'function'
        ? router.resolveSelection(provider, layers)
        : resolveSelection({ connector: provider, layers });
}
function profileFor(connector, profiles) {
    return Object.prototype.hasOwnProperty.call(profiles, connector) ? profiles[connector] : undefined;
}
/** Field by field in precedence order; the first layer that names an effort of either kind decides, and a lower layer's other kind is dropped. */
function effortChoiceOf(ordered) {
    for (const layer of ordered) {
        if (layer.effort !== undefined)
            return { kind: 'normalized', word: layer.effort };
        if (layer.nativeEffort !== undefined)
            return { kind: 'native', word: layer.nativeEffort };
    }
    return { kind: 'none' };
}
function levelsFor(profile, logical, catalog) {
    if (profile.levels.fromCatalog && catalog) {
        const entry = catalog.find((m) => m.id === logical);
        if (entry?.efforts && entry.efforts.length > 0)
            return entry.efforts;
    }
    const own = profile.levels.byModel?.[logical];
    if (own)
        return [...own];
    if (profile.levels.default)
        return [...profile.levels.default];
    return undefined;
}
function resolveWithoutProfile(input, ordered, reason) {
    for (const layer of ordered) {
        if (layer.weight !== undefined || layer.effort !== undefined || layer.family !== undefined) {
            const what = layer.weight !== undefined ? `weight "${layer.weight}"` : layer.effort !== undefined ? `effort "${layer.effort}"` : `family "${layer.family}"`;
            throw new registry_1.OperationError('capability_unknown', `${input.connector} cannot take ${what}: ${reason}. Name an exact model, and a program level with nativeEffort if you need one.`);
        }
    }
    const model = ordered.find((l) => l.model !== undefined)?.model;
    const choice = effortChoiceOf(ordered);
    const native = choice.kind === 'native' ? choice.word : undefined;
    const requested = { ...(model ? { model } : {}), ...(native ? { nativeEffort: native } : {}) };
    const binding = native ? 'option' : 'omitted';
    return {
        ...(model ? { model } : {}),
        effort: { ...(native ? { native } : {}), binding },
        receipt: {
            selectionContract: exports.SELECTION_CONTRACT,
            connector: input.connector,
            requested,
            defaulted: [],
            resolved: { model: model ?? null, effort: native ?? null, effortOmitted: !native },
            collapsed: false,
            collapse: { weight: false, effort: false },
            effort: { binding, applied: Boolean(native), mapped: native ?? null, note: `${reason}; the request was passed through as given` },
            mappingRevision: profiles_1.MAPPING_REVISION,
        },
    };
}
/**
 * Turns the owner's words into the program's own model id and level.
 * Precedence per field: call arguments, operation preset, saved name, connector defaults (medium weight, normal effort).
 */
function resolveSelection(input) {
    const profiles = input.profiles ?? profiles_1.PROFILES;
    const names = ['call', 'preset', 'savedName'];
    const layerMap = {};
    for (const n of names) {
        const l = input.layers[n];
        if (l)
            layerMap[n] = selectionFrom(l, n);
    }
    const ordered = names.map((n) => layerMap[n]).filter((l) => l !== undefined);
    const profile = profileFor(input.connector, profiles);
    if (!profile) {
        return resolveWithoutProfile(input, ordered, profiles_1.NO_PROFILE_REASONS[input.connector] ?? `${input.connector} has no selection profile yet`);
    }
    // model, family and weight go through the pure merge; effort has two kinds and is decided separately below
    const strip = (l) => l ? { model: l.model, family: l.family, weight: l.weight } : undefined;
    let merged;
    try {
        merged = (0, selection_1.mergeSelection)({
            call: strip(layerMap.call),
            preset: strip(layerMap.preset),
            savedName: strip(layerMap.savedName),
            connectorDefaults: { family: profile.family, weight: 'medium' },
        });
    }
    catch (err) {
        throw invalid(err instanceof Error ? err.message : String(err));
    }
    if (merged.family !== undefined && merged.family !== profile.family) {
        throw invalid(`family "${merged.family}" is not offered through ${input.connector}; its family is "${profile.family}"`);
    }
    const defaulted = [];
    const choice = effortChoiceOf(ordered);
    let weightUsed;
    let logical;
    let givenVariantLevel;
    if (merged.model !== undefined) {
        const exact = merged.model;
        if (profile.offered) {
            if (profile.offered.includes(exact))
                logical = exact;
            else {
                const v = (0, profiles_1.parseVariant)(profile, exact);
                if (!v) {
                    throw new registry_1.OperationError('model_unavailable', `model "${exact}" is not offered through ${input.connector}; it offers ${profile.offered.join(', ')}`);
                }
                logical = v.logical;
                givenVariantLevel = v.level;
            }
        }
        else
            logical = exact;
    }
    else {
        weightUsed = merged.weight;
        logical = (0, selection_1.resolveWeight)(profile.weights, weightUsed);
        if (!ordered.some((l) => l.weight !== undefined))
            defaulted.push('weight');
    }
    const weightValues = new Set([profile.weights.light, profile.weights.medium, profile.weights.heavy]);
    const weightCollapsed = weightUsed !== undefined && weightValues.size < 3;
    const requested = {
        ...(merged.model !== undefined ? { model: merged.model } : { weight: weightUsed, family: profile.family }),
    };
    if (merged.model !== undefined && merged.family !== undefined)
        requested.family = merged.family;
    const levels = levelsFor(profile, logical, input.catalog);
    let model = logical;
    let binding = profile.binding;
    let native;
    let mapped = null;
    let effortCollapsed = false;
    let applied = false;
    let note;
    if (givenVariantLevel !== undefined) {
        if (choice.kind !== 'none') {
            throw invalid(`model "${merged.model}" already names its level (${givenVariantLevel}); give the logical model "${logical}" with effort or nativeEffort instead`);
        }
        model = merged.model;
        native = givenVariantLevel;
        mapped = givenVariantLevel;
        applied = true;
        note = 'the model id already names the level';
    }
    else if (choice.kind === 'native') {
        requested.nativeEffort = choice.word;
        mapped = choice.word;
        if (profile.binding === 'not_settable') {
            binding = 'not_settable';
            note = `${input.connector} has no per-run effort setting; "${choice.word}" was not applied`;
        }
        else if (profile.binding === 'variant') {
            if (!levels || !levels.includes(choice.word)) {
                throw invalid(`${logical} has the levels ${(levels ?? []).join(', ')}; "${choice.word}" is not one of them`);
            }
            model = (0, profiles_1.variantId)(logical, choice.word);
            native = choice.word;
            applied = true;
        }
        else {
            native = choice.word;
            applied = true;
        }
    }
    else {
        const word = choice.kind === 'normalized' ? choice.word : 'normal';
        requested.effort = word;
        if (choice.kind === 'none')
            defaulted.push('effort');
        if (!levels) {
            if (choice.kind === 'normalized') {
                throw new registry_1.OperationError('capability_unknown', `the reasoning levels of ${logical} on ${input.connector} are not known, so effort "${word}" cannot be mapped; use nativeEffort for a program level`);
            }
            binding = 'omitted';
            note = `the reasoning levels of ${logical} are not known; no level was set`;
        }
        else {
            const support = (0, selection_1.eligibleLevels)(levels).length === 0 ? { kind: 'unsupported' } : { kind: 'levels', levels };
            const r = (0, selection_1.resolveEffort)(support, word);
            effortCollapsed = r.collapsed;
            if (r.omitted || r.native === undefined) {
                binding = 'omitted';
                note = `${logical} has no reasoning setting`;
            }
            else {
                mapped = r.native;
                if (profile.binding === 'not_settable') {
                    binding = 'not_settable';
                    note = `${input.connector} has no per-run effort setting; the mapping would have chosen "${r.native}" and it was not applied`;
                }
                else if (profile.binding === 'variant') {
                    model = (0, profiles_1.variantId)(logical, r.native);
                    native = r.native;
                    applied = true;
                }
                else {
                    native = r.native;
                    applied = true;
                }
            }
        }
    }
    const effortRes = { native: applied ? native : undefined, omitted: !applied, collapsed: effortCollapsed };
    const base = (0, selection_1.resolutionReceipt)({ model: merged.model, family: profile.family, weight: weightUsed }, model, effortRes, profiles_1.MAPPING_REVISION);
    const receipt = {
        selectionContract: exports.SELECTION_CONTRACT,
        connector: input.connector,
        requested,
        defaulted,
        resolved: {
            model: base.resolved.model,
            ...(model !== logical ? { logicalModel: logical } : {}),
            effort: base.resolved.effort,
            effortOmitted: base.resolved.effortOmitted,
        },
        collapsed: weightCollapsed || effortCollapsed,
        collapse: { weight: weightCollapsed, effort: effortCollapsed },
        effort: { binding, applied, mapped, ...(note ? { note } : {}) },
        mappingRevision: base.mappingRevision,
    };
    return { model, effort: { ...(applied && native !== undefined ? { native } : {}), binding }, receipt };
}
//# sourceMappingURL=resolve.js.map