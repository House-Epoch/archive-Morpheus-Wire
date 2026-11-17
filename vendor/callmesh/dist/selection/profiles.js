"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.NO_PROFILE_REASONS = exports.PROFILES = exports.MAPPING_REVISION = void 0;
exports.variantId = variantId;
exports.parseVariant = parseVariant;
/** Changes whenever any entry below changes; every receipt carries it. */
exports.MAPPING_REVISION = 'selection-profiles-2026-11-15.1';
const CLAUDE_LEVELS = ['low', 'medium', 'high', 'xhigh', 'max'];
const GPT_SIX = ['low', 'medium', 'high', 'xhigh', 'max', 'ultra'];
const GPT_FIVE = ['low', 'medium', 'high', 'xhigh', 'max'];
const GEMINI_THREE = ['low', 'medium', 'high'];
const GEMINI_FOUR = ['low', 'medium', 'high', 'xhigh'];
exports.PROFILES = {
    claude: {
        connector: 'claude',
        family: 'claude',
        weights: { light: 'haiku', medium: 'sonnet', heavy: 'fable' },
        // opus is reachable by exact name only
        levels: { default: CLAUDE_LEVELS },
        binding: 'option',
    },
    codex: {
        connector: 'codex',
        family: 'gpt',
        weights: { light: 'gpt-6-luna', medium: 'gpt-6.1-sol', heavy: 'gpt-6-astra' },
        // every other Codex model is reachable by exact name only; its levels come from the catalog alone
        levels: {
            fromCatalog: true,
            byModel: { 'gpt-6.1-sol': GPT_SIX, 'gpt-6-astra': GPT_SIX, 'gpt-6-luna': GPT_FIVE },
        },
        binding: 'config',
    },
    agy: {
        connector: 'agy',
        family: 'gemini',
        weights: { light: 'gemini-4-hydrogen', medium: 'gemini-4-argon', heavy: 'gemini-4-carbon' },
        offered: ['gemini-4-carbon', 'gemini-4-argon', 'gemini-4-hydrogen'],
        levels: {
            byModel: { 'gemini-4-carbon': GEMINI_THREE, 'gemini-4-argon': GEMINI_THREE, 'gemini-4-hydrogen': GEMINI_FOUR },
        },
        binding: 'variant',
    },
    kimi: {
        connector: 'kimi',
        family: 'kimi',
        weights: { light: 'kimi-code/k3', medium: 'kimi-code/k3.1-pro', heavy: 'kimi-code/k3.1-pro' },
        levels: { default: ['low', 'high', 'max'] },
        binding: 'not_settable',
    },
    muse: {
        connector: 'muse',
        family: 'muse',
        weights: { light: 'muse-wonder-full-1.0', medium: 'muse-wonder-full-1.0', heavy: 'muse-wonder-full-1.0' },
        // the program's own `none` and `minimal` are left out of the ranking
        levels: { default: GPT_SIX },
        binding: 'option',
    },
};
/** Connectors the owner has set aside: a weight or a normalized effort is refused with this reason; an exact model and a native level still work. */
exports.NO_PROFILE_REASONS = {
    grok: 'grok has no selection profile yet (set aside by the owner)',
};
/** The variant id of an antigravity model at a level. */
function variantId(logicalModel, level) {
    return `${logicalModel}-${level}`;
}
/** Splits an antigravity variant id into its logical model and level, or undefined when it is not a variant the profile lists. */
function parseVariant(profile, id) {
    if (!profile.offered)
        return undefined;
    for (const logical of profile.offered) {
        const levels = profile.levels.byModel?.[logical] ?? [];
        for (const level of levels)
            if (variantId(logical, level) === id)
                return { logical, level };
    }
    return undefined;
}
//# sourceMappingURL=profiles.js.map