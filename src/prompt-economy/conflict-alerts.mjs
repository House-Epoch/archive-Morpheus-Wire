import { inspectImageOverTextProse } from './compiler.mjs';

export const CONFLICT_ALERT_CONTRACT = 'contract.conflict_alert/1';

export const ORTHOGONAL_CARD_AXES = Object.freeze([
  'visual_style',
  'style_sheet',
  'layout',
  'movement',
  'performance',
  'color',
  'sound',
  'wardrobe',
  'state',
  'shot',
]);

const SLEEVELESS_WARDROBE_RE =
  /\b(?:sleeveless|strapless|tank\s+top|camisole|halter(?:neck)?|tube\s+top|spaghetti\s+strap(?:s)?|off[- ]the[- ]shoulder|no\s+sleeves)\b/i;

const SLEEVE_WEAR_RE =
  /\b(?:sleeve_tear|torn_sleeve|ripped_sleeve|frayed_cuff|rolled_sleeves|missing_sleeve|scorched_sleeve|stained_cuff|(?:torn|ripped|frayed|stained|scorched|rolled(?:\s+up)?|missing|bloodied|muddy)\s+(?:left\s+|right\s+)?sleeves?|(?:sleeve|cuff)\s+(?:tear|rip|fray|stain|scorch))\b/i;

const EXCLUSION_PREFIX_RE = /^(?:no|without|avoid|exclude|excluding|never)\s+/i;

const LAYOUT_LOOK_OR_MOOD_RE =
  /\b(?:dim|gloomy|moody|eerie|foreboding|sinister|cheerful|warm\s+glow|candlelight|sunlight|moonlight|foggy|misty|rainy|crimson|emerald|cobalt|gold|silver|mahogany|velvet|rusty|weathered|cobblestone|peeling\s+paint|stained\s+glass|desaturated|shadows?)\b/i;

const CAMERA_MOVE_OR_FRAMING_RE =
  /\b(?:pan|pans|panning|tilt|tilts|tilting|dolly|dollies|dollying|zoom|zooms|zooming|crane|tracking\s+shot|push\s+in|pull\s+(?:out|back)|whip\s+pan|rack\s+focus|steadicam|handheld\s+camera|close[- ]up|wide\s+shot|medium\s+shot|low\s+angle|high\s+angle|overhead\s+shot|dutch\s+angle|two[- ]shot|over[- ]the[- ]shoulder)\b/i;

const PERFORMANCE_TRAVEL_RE =
  /\b(?:walks?\s+to|runs?\s+to|flees?\s+(?:to|into|from)|enters?\s+(?:the|a)\s+(?:room|hall|kitchen|forest|alley|bedroom|street)|exits?\s+(?:the|a)\s+(?:room|hall|kitchen|forest|alley|bedroom|street)|crosses?\s+from\s+@?\w+\s+to\s+@?\w+)\b/i;

const QUOTED_DIALOGUE_RE = /"[^"\n]{2,}"|\b(?:says|speaks|whispers|shouts)\s*:\s*/i;

const STYLE_BLEED_RE =
  /\b(?:oil\s+painting|watercolor|cel[- ]shaded|photorealistic|hyper[- ]?realistic|anime\s+style|comic\s+book\s+style|noir\s+aesthetic|cyberpunk\s+aesthetic|35mm\s+film\s+grain|impasto|chiaroscuro)\b/i;

const AMBIENCE_WEATHER_RE =
  /\b(?:rain|thunder|lightning|wind|fog|mist|snow|crackling\s+fire|dripping\s+water|footsteps|distant\s+sirens)\b/i;

const STATE_WEAR_IN_WARDROBE_RE =
  /\b(?:bloodied|blood[- ]stained|torn|ripped|soaked|mud[- ]stained|muddy|scorched|charred|bruised|bandaged|slashed)\b/i;

const BASELINE_APPEARANCE_IN_STATE_RE =
  /\b(?:blue\s+eyes|green\s+eyes|brown\s+eyes|hazel\s+eyes|auburn\s+hair|black\s+hair|blonde\s+hair|height\s*:|base_appearance|facial\s+structure)\b/i;

const COLOR_OR_SOUND_IN_SHOT_RE =
  /\b(?:crushed\s+blacks|color\s+grade\s*:|palette\s*:|lone\s+cello|war\s+drums|musical\s+score\s*:|desaturated\s+teal\s+and\s+orange)\b/i;

const STYLE_SHEET_STORY_PROSE_RE =
  /\b(?:chapter|scene\s+\d+|protagonist|antagonist|speaks|whispers|walks\s+into|tp_\d{4,}|bt_\d{4,})\b/i;

const ANTONYM_GROUPS = Object.freeze([
  [['rain', 'raining', 'rainy', 'downpour', 'wet'], ['dry', 'sunny', 'clear_sky', 'clear sky', 'arid']],
  [['daylight', 'daytime', 'noon', 'sunlight', 'bright sun'], ['night', 'nighttime', 'midnight', 'pitch_black', 'pitch black']],
  [['smiling', 'smile', 'grinning'], ['frowning', 'frown', 'scowling', 'expressionless']],
  [['open_mouth', 'open mouth', 'speaking', 'talking'], ['closed_mouth', 'closed mouth', 'silent', 'lips sealed']],
  [['beard', 'bearded', 'stubble'], ['clean_shaven', 'clean shaven']],
  [['speech_balloons', 'speech balloons', 'lettering', 'captions'], ['unlettered', 'clean_art', 'clean art', 'no balloons']],
  [['glasses', 'eyeglasses', 'spectacles'], ['no_glasses', 'no glasses', 'without glasses']],
]);

function assertNonEmptyString(value, fieldName) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new Error(`${CONFLICT_ALERT_CONTRACT} requires non-empty string "${fieldName}"`);
  }
  return value.trim();
}

function validateWhereToFix(whereToFix) {
  if (!whereToFix || typeof whereToFix !== 'object' || Array.isArray(whereToFix)) {
    throw new Error(`${CONFLICT_ALERT_CONTRACT} requires a "whereToFix" object`);
  }
  const normalized = {
    primaryCardId: assertNonEmptyString(whereToFix.primaryCardId, 'whereToFix.primaryCardId'),
    primaryCardType: assertNonEmptyString(whereToFix.primaryCardType, 'whereToFix.primaryCardType'),
    primaryFacet: assertNonEmptyString(whereToFix.primaryFacet, 'whereToFix.primaryFacet'),
  };
  if (whereToFix.conflictingCardId !== undefined) {
    normalized.conflictingCardId = assertNonEmptyString(whereToFix.conflictingCardId, 'whereToFix.conflictingCardId');
  }
  if (whereToFix.conflictingCardType !== undefined) {
    normalized.conflictingCardType = assertNonEmptyString(whereToFix.conflictingCardType, 'whereToFix.conflictingCardType');
  }
  if (whereToFix.conflictingFacet !== undefined) {
    normalized.conflictingFacet = assertNonEmptyString(whereToFix.conflictingFacet, 'whereToFix.conflictingFacet');
  }
  return normalized;
}

function validateSuggestedPatches(suggestedPatches) {
  if (!Array.isArray(suggestedPatches) || suggestedPatches.length === 0) {
    throw new Error(`${CONFLICT_ALERT_CONTRACT} requires non-empty "suggestedPatches" array`);
  }
  return suggestedPatches.map((patch, index) => {
    if (!patch || typeof patch !== 'object' || Array.isArray(patch)) {
      throw new Error(`suggestedPatches[${index}] must be an object`);
    }
    const normalized = {
      operation: assertNonEmptyString(patch.operation, `suggestedPatches[${index}].operation`),
      cardId: assertNonEmptyString(patch.cardId, `suggestedPatches[${index}].cardId`),
      facet: assertNonEmptyString(patch.facet, `suggestedPatches[${index}].facet`),
    };
    if (patch.suggestedValueHint !== undefined) {
      normalized.suggestedValueHint = patch.suggestedValueHint;
    }
    return normalized;
  });
}

/**
 * Builds a validated gentle (`blocking: false`) `contract.conflict_alert/1` record
 * guaranteed to carry actionable WHERE (`whereToFix`) and HOW (`howToFix`, `suggestedPatches`) guidance.
 * @param {{
 *   alertId?: string,
 *   code: string,
 *   severity?: 'gentle' | 'advisory' | 'warning',
 *   blocking?: boolean,
 *   message: string,
 *   whereToFix: {
 *     primaryCardId: string,
 *     primaryCardType: string,
 *     primaryFacet: string,
 *     conflictingCardId?: string,
 *     conflictingCardType?: string,
 *     conflictingFacet?: string
 *   },
 *   howToFix: string,
 *   suggestedPatches: Array<{ operation: string, cardId: string, facet: string, suggestedValueHint?: unknown }>
 * }} params
 */
export function buildConflictAlert(params) {
  if (!params || typeof params !== 'object') {
    throw new Error(`${CONFLICT_ALERT_CONTRACT} requires an options object`);
  }
  if (params.blocking === true) {
    throw new Error(`${CONFLICT_ALERT_CONTRACT} alerts must remain gentle (blocking: false)`);
  }

  const whereToFix = validateWhereToFix(params.whereToFix);
  const howToFix = assertNonEmptyString(params.howToFix, 'howToFix');
  const suggestedPatches = validateSuggestedPatches(params.suggestedPatches);
  const code = assertNonEmptyString(params.code, 'code');
  const message = assertNonEmptyString(params.message, 'message');
  const alertId =
    typeof params.alertId === 'string' && params.alertId.trim()
      ? params.alertId.trim()
      : `alert:${code}:${whereToFix.primaryCardId}:${whereToFix.primaryFacet}`;

  return {
    contract: CONFLICT_ALERT_CONTRACT,
    alertId,
    projectId: assertNonEmptyString(params.projectId ?? 'proj_default', 'projectId'),
    origin: params.origin ?? 'checker',
    blocking: false,
    code,
    message,
    whereToFix,
    howToFix,
    suggestedPatches,
  };
}

function getCardId(card, fallback) {
  return String(card?.cardId ?? card?.id ?? fallback);
}

function findMatchingFacet(card, candidateFields, matcher) {
  if (!card || typeof card !== 'object') return null;
  for (const field of candidateFields) {
    const val = card[field];
    if (val === undefined || val === null) continue;
    if (Array.isArray(val)) {
      for (const item of val) {
        const str = String(item);
        const match = str.match(matcher);
        if (match) return { facet: field, value: str, match: match[0] };
      }
    } else if (typeof val === 'boolean') {
      continue;
    } else {
      const str = String(val);
      const match = str.match(matcher);
      if (match) return { facet: field, value: str, match: match[0] };
    }
  }
  return null;
}

function detectWardrobeSleeveless(wardrobeCard) {
  if (!wardrobeCard || typeof wardrobeCard !== 'object') return null;
  if (wardrobeCard.sleeves === 'none' || wardrobeCard.sleeves === false) {
    return { facet: 'sleeves', value: String(wardrobeCard.sleeves), match: 'sleeveless' };
  }
  return findMatchingFacet(
    wardrobeCard,
    ['garment', 'silhouette', 'sleeveStyle', 'sleeves', 'cut', 'description', 'tags', 'inclusions', 'details', 'label', 'title'],
    SLEEVELESS_WARDROBE_RE,
  );
}

function detectStateSleeveWear(stateCard) {
  if (!stateCard || typeof stateCard !== 'object') return null;
  return findMatchingFacet(
    stateCard,
    ['wear', 'wearTags', 'wardrobeWear', 'tags', 'condition', 'details', 'description', 'inclusions'],
    SLEEVE_WEAR_RE,
  );
}

function wardrobeMatchesState(wardrobeCard, stateCard) {
  const sWardrobeId = stateCard?.wardrobeCardId ?? stateCard?.wardrobeId;
  const wId = getCardId(wardrobeCard, '');
  if (sWardrobeId && wId) {
    return String(sWardrobeId) === wId;
  }
  if (stateCard?.entityId && wardrobeCard?.entityId) {
    return String(stateCard.entityId) === String(wardrobeCard.entityId);
  }
  return true;
}

function toDirectiveList(value) {
  if (value === undefined || value === null) return [];
  if (Array.isArray(value)) {
    return value.map((item) => String(item).trim()).filter(Boolean);
  }
  if (typeof value === 'string') {
    return value.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);
  }
  return [String(value).trim()].filter(Boolean);
}

function normalizeConcept(raw) {
  return raw
    .toLowerCase()
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function stripExclusionNegation(concept) {
  return concept.replace(EXCLUSION_PREFIX_RE, '').trim();
}

function conceptsContradict(rawInclusion, rawExclusion) {
  const incNorm = normalizeConcept(rawInclusion);
  const excNorm = normalizeConcept(rawExclusion);
  const excCore = stripExclusionNegation(excNorm);

  if (!incNorm || !excCore) return false;
  if (incNorm === excNorm || incNorm === excCore) return true;

  const incWords = new Set(incNorm.split(' '));
  const excWords = excCore.split(' ');
  if (excWords.length === 1 && incWords.has(excWords[0]) && excWords[0].length >= 3) {
    return true;
  }
  const incTokens = incNorm.split(' ');
  if (incTokens.length === 1 && new Set(excWords).has(incTokens[0]) && incTokens[0].length >= 3) {
    return true;
  }

  for (const [sideA, sideB] of ANTONYM_GROUPS) {
    const normA = sideA.map(normalizeConcept);
    const normB = sideB.map(normalizeConcept);
    const incInA = normA.some((term) => incNorm === term || incNorm.includes(term));
    const excInB = normB.some((term) => excNorm === term || excCore === term || excNorm.includes(term));
    const incInB = normB.some((term) => incNorm === term || incNorm.includes(term));
    const excInA = normA.some((term) => excNorm === term || excCore === term || excNorm.includes(term));
    if ((incInA && excInB) || (incInB && excInA)) {
      return true;
    }
  }

  return false;
}

function detectInclusionExclusionConflictsOnCard(card, defaultType) {
  if (!card || typeof card !== 'object') return [];
  const cardId = getCardId(card, `${defaultType}_unknown`);
  const cardType = String(card.cardType ?? card.type ?? defaultType);
  const inclusions = toDirectiveList(card.inclusions);
  const exclusions = toDirectiveList(card.exclusions);
  if (inclusions.length === 0 || exclusions.length === 0) return [];

  const alerts = [];
  const seenPairs = new Set();

  for (const inc of inclusions) {
    for (const exc of exclusions) {
      if (!conceptsContradict(inc, exc)) continue;
      const pairKey = `${cardId}:${inc.toLowerCase()}::${exc.toLowerCase()}`;
      if (seenPairs.has(pairKey)) continue;
      seenPairs.add(pairKey);

      alerts.push(
        buildConflictAlert({
          alertId: `alert:contradiction:${cardId}:${normalizeConcept(inc).replace(/\s+/g, '_')}`,
          code: 'contradictory_inclusions_exclusions',
          severity: 'gentle',
          blocking: false,
          message: `${cardType} card "${cardId}" has contradictory directives: "${inc}" in inclusions vs "${exc}" in exclusions.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: cardType,
            primaryFacet: 'inclusions',
            conflictingCardId: cardId,
            conflictingCardType: cardType,
            conflictingFacet: 'exclusions',
          },
          howToFix: `On ${cardType} card "${cardId}", remove "${exc}" from "exclusions" if "${inc}" belongs in the frame, or remove "${inc}" from "inclusions" if "${exc}" should stay excluded.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet: 'exclusions',
              suggestedValueHint: exc,
            },
            {
              operation: 'remove',
              cardId,
              facet: 'inclusions',
              suggestedValueHint: inc,
            },
          ],
        }),
      );
    }
  }

  return alerts;
}

function detectShotLookLeakAlerts(shotCard, styleSheetApproved) {
  if (!shotCard || typeof shotCard !== 'object') return [];
  const cardId = getCardId(shotCard, 'shot_unknown');
  const cardType = String(shotCard.cardType ?? shotCard.type ?? 'shot');
  const facet = shotCard.shotProse !== undefined
    ? 'shotProse'
    : shotCard.prose !== undefined
      ? 'prose'
      : 'actionProse';
  const prose = shotCard[facet];
  if (typeof prose !== 'string' || !prose.trim()) return [];

  const findings = inspectImageOverTextProse(prose, { styleSheetApproved });
  if (findings.length === 0) return [];

  return findings.map((finding, idx) => {
    const isStyle = finding.kind === 'style_dump';
    const conflictingCardId = isStyle
      ? (shotCard.styleSheetCardId ?? undefined)
      : (shotCard.entityCardId ?? shotCard.characterCardId ?? undefined);
    const conflictingCardType = conflictingCardId
      ? (isStyle ? 'style_sheet' : 'character')
      : undefined;
    const conflictingFacet = conflictingCardId
      ? (isStyle ? 'style_sheet' : 'base_appearance')
      : undefined;

    return buildConflictAlert({
      alertId: `alert:look_leak:${cardId}:${finding.label}:${idx}`,
      code: 'shot_prose_look_leak',
      severity: 'gentle',
      blocking: false,
      message: `Shot card "${cardId}" field "${facet}" leaked ${isStyle ? 'style' : 'baseline appearance'} descriptor "${finding.match}".`,
      whereToFix: {
        primaryCardId: cardId,
        primaryCardType: cardType,
        primaryFacet: facet,
        ...(conflictingCardId ? { conflictingCardId } : {}),
        ...(conflictingCardType ? { conflictingCardType } : {}),
        ...(conflictingFacet ? { conflictingFacet } : {}),
      },
      howToFix: `On ${cardType} card "${cardId}", remove "${finding.match}" from "${facet}" so visual look flows from the bound reference card; keep only active story-moment directing prose.`,
      suggestedPatches: [
        {
          operation: 'remove',
          cardId,
          facet,
          suggestedValueHint: finding.match,
        },
      ],
    });
  });
}

/**
 * Detects prompt & wardrobe/state authoring conflicts and emits gentle (`blocking: false`)
 * `contract.conflict_alert/1` records carrying explicit WHERE and HOW repair instructions.
 * @param {{
 *   wardrobeCards?: Array<Record<string, unknown>>,
 *   stateCards?: Array<Record<string, unknown>>,
 *   shotCards?: Array<Record<string, unknown>>,
 *   wardrobe?: Record<string, unknown>,
 *   state?: Record<string, unknown>,
 *   shot?: Record<string, unknown>,
 *   shotProse?: string,
 *   shotCardId?: string,
 *   inclusions?: unknown,
 *   exclusions?: unknown,
 *   cardId?: string,
 *   cardType?: string,
 *   styleSheetApproved?: boolean
 * }} [input]
 */
export function detectPromptAndWardrobeConflicts(input = {}) {
  const alerts = [];
  const styleSheetApproved = input.styleSheetApproved !== false;

  const wardrobeCards = [
    ...(Array.isArray(input.wardrobeCards) ? input.wardrobeCards : []),
    ...(input.wardrobe ? [input.wardrobe] : []),
  ];
  const stateCards = [
    ...(Array.isArray(input.stateCards) ? input.stateCards : []),
    ...(input.state ? [input.state] : []),
  ];
  const shotCards = [
    ...(Array.isArray(input.shotCards) ? input.shotCards : []),
    ...(input.shot ? [input.shot] : []),
  ];

  if (
    typeof input.shotProse === 'string' ||
    input.inclusions !== undefined ||
    input.exclusions !== undefined
  ) {
    shotCards.push({
      cardId: input.shotCardId ?? input.cardId ?? 'shot_inline',
      cardType: input.cardType ?? 'shot',
      ...(typeof input.shotProse === 'string' ? { shotProse: input.shotProse } : {}),
      ...(input.inclusions !== undefined ? { inclusions: input.inclusions } : {}),
      ...(input.exclusions !== undefined ? { exclusions: input.exclusions } : {}),
    });
  }

  for (const wardrobeCard of wardrobeCards) {
    const sleeveless = detectWardrobeSleeveless(wardrobeCard);
    if (sleeveless) {
      const wardrobeId = getCardId(wardrobeCard, 'wardrobe_unknown');
      for (const stateCard of stateCards) {
        if (!wardrobeMatchesState(wardrobeCard, stateCard)) continue;
        const sleeveWear = detectStateSleeveWear(stateCard);
        if (!sleeveWear) continue;

        const stateId = getCardId(stateCard, 'state_unknown');
        alerts.push(
          buildConflictAlert({
            alertId: `alert:wardrobe_sleeve:${stateId}:${wardrobeId}`,
            code: 'wardrobe_state_wear_conflict',
            severity: 'gentle',
            blocking: false,
            message: `Wardrobe card "${wardrobeId}" is "${sleeveless.match}" (${sleeveless.facet}), conflicting with sleeve-specific wear "${sleeveWear.match}" on State card "${stateId}" (${sleeveWear.facet}).`,
            whereToFix: {
              primaryCardId: stateId,
              primaryCardType: 'state',
              primaryFacet: sleeveWear.facet,
              conflictingCardId: wardrobeId,
              conflictingCardType: 'wardrobe',
              conflictingFacet: sleeveless.facet,
            },
            howToFix: `On State card "${stateId}", remove "${sleeveWear.match}" from "${sleeveWear.facet}" (or replace with generic wear like "hem_tear"), or update Wardrobe card "${wardrobeId}" field "${sleeveless.facet}" to a sleeved garment.`,
            suggestedPatches: [
              {
                operation: 'remove',
                cardId: stateId,
                facet: sleeveWear.facet,
                suggestedValueHint: sleeveWear.match,
              },
              {
                operation: 'add',
                cardId: stateId,
                facet: sleeveWear.facet,
                suggestedValueHint: 'hem_tear',
              },
            ],
          }),
        );
      }
    }
    alerts.push(...detectInclusionExclusionConflictsOnCard(wardrobeCard, 'wardrobe'));
  }

  for (const stateCard of stateCards) {
    alerts.push(...detectInclusionExclusionConflictsOnCard(stateCard, 'state'));
  }

  for (const shotCard of shotCards) {
    alerts.push(...detectInclusionExclusionConflictsOnCard(shotCard, 'shot'));
    alerts.push(...detectShotLookLeakAlerts(shotCard, styleSheetApproved));
  }

  return alerts;
}

function normalizeLinkRef(ref) {
  if (typeof ref !== 'string') return '';
  return ref.trim().replace(/^@/, '').toLowerCase();
}

function getLayoutOwnerKey(layout) {
  return normalizeLinkRef(layout?.owner || layout?.locationId || layout?.name || getCardId(layout, ''));
}

function validateLayoutAxis(layoutCards, projectId) {
  const alerts = [];
  const byOwner = new Map();

  for (const layout of layoutCards) {
    if (!layout || typeof layout !== 'object') continue;
    const cardId = getCardId(layout, 'layout_unknown');
    const ownerKey = getLayoutOwnerKey(layout);
    if (ownerKey) byOwner.set(ownerKey, layout);

    // 1. Mood / surface / color / lighting bleed inside layout
    const lookLeak = findMatchingFacet(
      layout,
      ['footprint', 'notes', 'description', 'mood', 'lighting', 'surfaces', 'colors', 'level'],
      LAYOUT_LOOK_OR_MOOD_RE,
    );
    if (lookLeak || layout.mood !== undefined || layout.lighting !== undefined || layout.colors !== undefined) {
      const facet = lookLeak?.facet ?? (layout.mood !== undefined ? 'mood' : layout.lighting !== undefined ? 'lighting' : 'colors');
      const matchVal = lookLeak?.match ?? String(layout[facet] ?? facet);
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:layout_look_bleed:${cardId}:${facet}`,
          code: 'mood_or_look_in_layout',
          message: `Layout card "${cardId}" field "${facet}" describes surface/color/lighting/mood ("${matchVal}"); Layout owns physical structure only.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'layout',
            primaryFacet: facet,
          },
          howToFix: `Remove surface, color, lighting, or mood details ("${matchVal}") from Layout card "${cardId}" and move appearance to Entity or atmosphere to Ambience/Color.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet,
              suggestedValueHint: matchVal,
            },
          ],
        }),
      );
    }
  }

  // 2. Symmetric two-way openings
  for (const layout of layoutCards) {
    if (!layout || typeof layout !== 'object') continue;
    const cardId = getCardId(layout, 'layout_unknown');
    const ownerKey = getLayoutOwnerKey(layout);
    const openings = Array.isArray(layout.openings) ? layout.openings : [];
    for (const op of openings) {
      const targetKey = normalizeLinkRef(op?.to);
      if (!targetKey) continue;
      const targetLayout = byOwner.get(targetKey);
      if (!targetLayout) continue;
      const targetOpenings = Array.isArray(targetLayout.openings) ? targetLayout.openings : [];
      const hasReturn = targetOpenings.some((rev) => normalizeLinkRef(rev?.to) === ownerKey);
      if (!hasReturn) {
        const targetCardId = getCardId(targetLayout, targetKey);
        alerts.push(
          buildConflictAlert({
            projectId,
            alertId: `alert:asymmetric_opening:${cardId}:${targetCardId}`,
            code: 'asymmetric_layout_opening',
            message: `Layout "${cardId}" opens to "@${targetKey}" via "${op.through || 'opening'}", but "@${targetKey}" ("${targetCardId}") has no reciprocal opening back to "@${ownerKey}".`,
            whereToFix: {
              primaryCardId: targetCardId,
              primaryCardType: 'layout',
              primaryFacet: 'openings',
              conflictingCardId: cardId,
              conflictingCardType: 'layout',
              conflictingFacet: 'openings',
            },
            howToFix: `Add reciprocal opening { "to": "@${ownerKey}", "through": "${op.through || 'door'}" } to Layout "${targetCardId}".`,
            suggestedPatches: [
              {
                operation: 'add',
                cardId: targetCardId,
                facet: 'openings',
                suggestedValueHint: { to: `@${ownerKey}`, through: op.through || 'door' },
              },
            ],
          }),
        );
      }
    }
  }

  // 3. Acyclic `within` graph
  const reportedCycle = new Set();
  for (const layout of layoutCards) {
    if (!layout || typeof layout !== 'object') continue;
    const startOwner = getLayoutOwnerKey(layout);
    if (!startOwner) continue;
    const visited = new Set([startOwner]);
    let curr = layout;
    while (curr && curr.within) {
      const parentKey = normalizeLinkRef(curr.within);
      if (!parentKey) break;
      if (visited.has(parentKey)) {
        const cardId = getCardId(curr, startOwner);
        if (!reportedCycle.has(cardId)) {
          reportedCycle.add(cardId);
          alerts.push(
            buildConflictAlert({
              projectId,
              alertId: `alert:cyclic_within:${cardId}`,
              code: 'cyclic_layout_within',
              message: `Layout card "${cardId}" creates a cycle in the "within" hierarchy pointing to "@${parentKey}".`,
              whereToFix: {
                primaryCardId: cardId,
                primaryCardType: 'layout',
                primaryFacet: 'within',
              },
              howToFix: `Clear or reparent "within" on Layout card "${cardId}" so location containment forms an acyclic tree.`,
              suggestedPatches: [
                {
                  operation: 'remove',
                  cardId,
                  facet: 'within',
                  suggestedValueHint: curr.within,
                },
              ],
            }),
          );
        }
        break;
      }
      visited.add(parentKey);
      curr = byOwner.get(parentKey);
    }
  }

  return { alerts, layoutByOwner: byOwner };
}

function validateMovementAxis(movementCards, layoutByOwner, projectId) {
  const alerts = [];
  for (const move of movementCards) {
    if (!move || typeof move !== 'object') continue;
    const cardId = getCardId(move, 'movement_unknown');

    // Camera moves belong to Shot, never Movement
    const camBleed = findMatchingFacet(move, ['manner', 'notes', 'description', 'action'], CAMERA_MOVE_OR_FRAMING_RE);
    if (camBleed || move.camera !== undefined) {
      const facet = camBleed?.facet ?? 'camera';
      const matchVal = camBleed?.match ?? 'camera';
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:camera_in_movement:${cardId}`,
          code: 'camera_move_in_movement',
          message: `Movement card "${cardId}" field "${facet}" contains camera direction ("${matchVal}"); camera movement belongs to Shot.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'movement',
            primaryFacet: facet,
          },
          howToFix: `Remove camera direction ("${matchVal}") from Movement card "${cardId}" and place it in Shot.camera.movement.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet,
              suggestedValueHint: matchVal,
            },
          ],
        }),
      );
    }

    // Cross-place movement must follow a declared Layout opening when both layouts are present
    const fromKey = normalizeLinkRef(move.from_place ?? move.fromPlace);
    const toKey = normalizeLinkRef(move.to_place ?? move.toPlace);
    if (fromKey && toKey && fromKey !== toKey && layoutByOwner.has(fromKey) && layoutByOwner.has(toKey)) {
      const fromLayout = layoutByOwner.get(fromKey);
      const hasOpening = (fromLayout.openings || []).some((op) => normalizeLinkRef(op?.to) === toKey);
      if (!hasOpening) {
        const fromLayoutId = getCardId(fromLayout, fromKey);
        alerts.push(
          buildConflictAlert({
            projectId,
            alertId: `alert:movement_no_opening:${cardId}`,
            code: 'movement_missing_layout_opening',
            message: `Movement "${cardId}" moves from "@${fromKey}" to "@${toKey}", but Layout "${fromLayoutId}" has no opening to "@${toKey}".`,
            whereToFix: {
              primaryCardId: fromLayoutId,
              primaryCardType: 'layout',
              primaryFacet: 'openings',
              conflictingCardId: cardId,
              conflictingCardType: 'movement',
              conflictingFacet: 'to_place',
            },
            howToFix: `Add an opening to "@${toKey}" on Layout "${fromLayoutId}" (and reciprocal opening back), or route Movement "${cardId}" through intermediate connected places.`,
            suggestedPatches: [
              {
                operation: 'add',
                cardId: fromLayoutId,
                facet: 'openings',
                suggestedValueHint: { to: `@${toKey}`, through: 'door' },
              },
            ],
          }),
        );
      }
    }
  }
  return alerts;
}

function parseBeatSpan(beats) {
  if (typeof beats !== 'string') return null;
  const m = beats.match(/bt_(\d+)\s*[-:]\s*bt_(\d+)/i);
  if (m) return [Number(m[1]), Number(m[2])];
  const single = beats.match(/bt_(\d+)/i);
  if (single) return [Number(single[1]), Number(single[1])];
  return null;
}

function validatePerformanceAxis(performanceCards, projectId) {
  const alerts = [];
  const spansBySubject = new Map();

  for (const perf of performanceCards) {
    if (!perf || typeof perf !== 'object') continue;
    const cardId = getCardId(perf, 'performance_unknown');

    const camBleed = findMatchingFacet(
      perf,
      ['emotion', 'expression', 'gestures', 'notes', 'description'],
      CAMERA_MOVE_OR_FRAMING_RE,
    );
    if (camBleed || perf.camera !== undefined) {
      const facet = camBleed?.facet ?? 'camera';
      const matchVal = camBleed?.match ?? 'camera';
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:camera_in_perf:${cardId}:${facet}`,
          code: 'camera_move_in_performance',
          message: `Performance card "${cardId}" field "${facet}" contains camera framing/movement ("${matchVal}"); camera belongs to Shot.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'performance',
            primaryFacet: facet,
          },
          howToFix: `Remove camera cue ("${matchVal}") from Performance card "${cardId}" and put camera framing/movement on the Shot card.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet,
              suggestedValueHint: matchVal,
            },
          ],
        }),
      );
    }

    const travelBleed = findMatchingFacet(perf, ['gestures', 'notes', 'description'], PERFORMANCE_TRAVEL_RE);
    if (travelBleed || perf.from_place !== undefined || perf.to_place !== undefined) {
      const facet = travelBleed?.facet ?? (perf.from_place !== undefined ? 'from_place' : 'to_place');
      const matchVal = travelBleed?.match ?? String(perf[facet] ?? facet);
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:travel_in_perf:${cardId}`,
          code: 'movement_in_performance',
          message: `Performance card "${cardId}" field "${facet}" encodes location travel ("${matchVal}"); physical travel belongs to Movement.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'performance',
            primaryFacet: facet,
          },
          howToFix: `Keep Performance "${cardId}" to in-place emotion, facial expression, and gestures; move place-to-place travel ("${matchVal}") to a Movement card.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet,
              suggestedValueHint: matchVal,
            },
          ],
        }),
      );
    }

    const dlgBleed = findMatchingFacet(perf, ['emotion', 'expression', 'gestures', 'notes'], QUOTED_DIALOGUE_RE);
    if (dlgBleed || perf.dialogue !== undefined || perf.line !== undefined) {
      const facet = dlgBleed?.facet ?? (perf.dialogue !== undefined ? 'dialogue' : 'line');
      const matchVal = dlgBleed?.match ?? String(perf[facet] ?? facet);
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:dialogue_in_perf:${cardId}`,
          code: 'dialogue_in_performance',
          message: `Performance card "${cardId}" field "${facet}" contains spoken dialogue ("${matchVal}"); spoken lines belong to Dialogue.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'performance',
            primaryFacet: facet,
          },
          howToFix: `Move spoken lines out of Performance "${cardId}" into Dialogue cards and describe only emotional/physical delivery here.`,
          suggestedPatches: [
            {
              operation: 'remove',
              cardId,
              facet,
              suggestedValueHint: matchVal,
            },
          ],
        }),
      );
    }

    const subj = normalizeLinkRef(perf.subject);
    const span = parseBeatSpan(perf.beats);
    if (subj && span) {
      const prevList = spansBySubject.get(subj) || [];
      for (const prev of prevList) {
        if (span[0] <= prev.span[1] && prev.span[0] <= span[1]) {
          alerts.push(
            buildConflictAlert({
              projectId,
              alertId: `alert:perf_overlap:${cardId}:${prev.cardId}`,
              code: 'overlapping_performance_beats',
              message: `Performance "${cardId}" (${perf.beats}) overlaps "${prev.cardId}" (${prev.beats}) for entity "@${subj}".`,
              whereToFix: {
                primaryCardId: cardId,
                primaryCardType: 'performance',
                primaryFacet: 'beats',
                conflictingCardId: prev.cardId,
                conflictingCardType: 'performance',
                conflictingFacet: 'beats',
              },
              howToFix: `Adjust beat ranges on Performance "${cardId}" and "${prev.cardId}" so one entity never has overlapping Performance cards.`,
              suggestedPatches: [
                {
                  operation: 'replace',
                  cardId,
                  facet: 'beats',
                  suggestedValueHint: `bt_${String(prev.span[1] + 1).padStart(4, '0')}-bt_${String(Math.max(prev.span[1] + 1, span[1])).padStart(4, '0')}`,
                },
              ],
            }),
          );
        }
      }
      prevList.push({ cardId, beats: perf.beats, span });
      spansBySubject.set(subj, prevList);
    }
  }
  return alerts;
}

function validateColorAndSoundAxes(colorCards, soundCards, projectId) {
  const alerts = [];

  for (const color of colorCards) {
    if (!color || typeof color !== 'object') continue;
    const cardId = getCardId(color, 'color_unknown');
    const styleLeak = findMatchingFacet(color, ['grade', 'palette', 'notes'], STYLE_BLEED_RE);
    if (styleLeak) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:style_in_color:${cardId}`,
          code: 'visual_style_in_color',
          message: `Color card "${cardId}" field "${styleLeak.facet}" contains visual medium style ("${styleLeak.match}"); medium style belongs to Style sheet.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'color',
            primaryFacet: styleLeak.facet,
          },
          howToFix: `Remove medium style descriptor ("${styleLeak.match}") from Color card "${cardId}" and keep only grading treatment and palette.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: styleLeak.facet, suggestedValueHint: styleLeak.match },
          ],
        }),
      );
    }
    const ambLeak = findMatchingFacet(color, ['grade', 'notes'], AMBIENCE_WEATHER_RE);
    if (ambLeak) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:ambience_in_color:${cardId}`,
          code: 'ambience_in_color',
          message: `Color card "${cardId}" field "${ambLeak.facet}" contains world weather/ambience ("${ambLeak.match}"); sensory atmosphere belongs to Ambience.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'color',
            primaryFacet: ambLeak.facet,
          },
          howToFix: `Move weather/sensory element ("${ambLeak.match}") out of Color card "${cardId}" into Ambience.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: ambLeak.facet, suggestedValueHint: ambLeak.match },
          ],
        }),
      );
    }
  }

  for (const sound of soundCards) {
    if (!sound || typeof sound !== 'object') continue;
    const cardId = getCardId(sound, 'sound_unknown');
    const dlgLeak = findMatchingFacet(sound, ['score', 'effects', 'notes'], QUOTED_DIALOGUE_RE);
    if (dlgLeak) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:dialogue_in_sound:${cardId}`,
          code: 'dialogue_in_sound',
          message: `Sound card "${cardId}" field "${dlgLeak.facet}" contains spoken dialogue ("${dlgLeak.match}"); spoken lines belong to Dialogue.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'sound',
            primaryFacet: dlgLeak.facet,
          },
          howToFix: `Move spoken dialogue ("${dlgLeak.match}") from Sound card "${cardId}" into Dialogue cards; keep only score and effects on Sound.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: dlgLeak.facet, suggestedValueHint: dlgLeak.match },
          ],
        }),
      );
    }
  }

  return alerts;
}

function validateWardrobeStateAndStyleAxes(wardrobeCards, stateCards, styleSheetCards, projectId) {
  const alerts = [];

  for (const wardrobe of wardrobeCards) {
    if (!wardrobe || typeof wardrobe !== 'object') continue;
    const cardId = getCardId(wardrobe, 'wardrobe_unknown');
    const wearInWardrobe = findMatchingFacet(
      wardrobe,
      ['garment', 'garmentSummary', 'description', 'notes', 'tags'],
      STATE_WEAR_IN_WARDROBE_RE,
    );
    if (wearInWardrobe) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:wear_in_wardrobe:${cardId}`,
          code: 'state_wear_in_wardrobe',
          message: `Wardrobe card "${cardId}" field "${wearInWardrobe.facet}" contains temporary condition/wear ("${wearInWardrobe.match}"); wear belongs to State.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'wardrobe',
            primaryFacet: wearInWardrobe.facet,
          },
          howToFix: `Keep Wardrobe card "${cardId}" to the clean garment and move temporary wear ("${wearInWardrobe.match}") to the State card.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: wearInWardrobe.facet, suggestedValueHint: wearInWardrobe.match },
          ],
        }),
      );
    }
  }

  for (const state of stateCards) {
    if (!state || typeof state !== 'object') continue;
    const cardId = getCardId(state, 'state_unknown');
    const baseLeak = findMatchingFacet(
      state,
      ['wear', 'wearTags', 'body', 'description', 'notes'],
      BASELINE_APPEARANCE_IN_STATE_RE,
    );
    if (baseLeak) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:baseline_in_state:${cardId}`,
          code: 'baseline_appearance_in_state',
          message: `State card "${cardId}" field "${baseLeak.facet}" restates baseline appearance ("${baseLeak.match}"); baseline look belongs on Entity/Character sheet.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'state',
            primaryFacet: baseLeak.facet,
          },
          howToFix: `Describe only what changed in State card "${cardId}" (age, body change, wardrobe link, wear) and keep permanent traits on Entity.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: baseLeak.facet, suggestedValueHint: baseLeak.match },
          ],
        }),
      );
    }
  }

  for (const styleCard of styleSheetCards) {
    if (!styleCard || typeof styleCard !== 'object') continue;
    const cardId = getCardId(styleCard, 'style_sheet_unknown');
    const storyLeak = findMatchingFacet(
      styleCard,
      ['notes', 'exclusions', 'prompt', 'visual_style', 'description'],
      STYLE_SHEET_STORY_PROSE_RE,
    );
    if (storyLeak) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:story_in_style_sheet:${cardId}`,
          code: 'style_sheet_story_leak',
          message: `Style sheet "${cardId}" field "${storyLeak.facet}" mentions story content ("${storyLeak.match}"); Style sheet must describe aesthetic principles only.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'style_sheet',
            primaryFacet: storyLeak.facet,
          },
          howToFix: `Remove story/beat/character wording ("${storyLeak.match}") from Style sheet "${cardId}".`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: storyLeak.facet, suggestedValueHint: storyLeak.match },
          ],
        }),
      );
    }
  }

  return alerts;
}

function validateShotAxisExtras(shotCards, projectId) {
  const alerts = [];
  for (const shot of shotCards) {
    if (!shot || typeof shot !== 'object') continue;
    const cardId = getCardId(shot, 'shot_unknown');

    if (typeof shot.visual_style === 'string' && shot.visual_style.trim()) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:visual_style_on_shot:${cardId}`,
          code: 'visual_style_on_shot',
          message: `Shot card "${cardId}" declares manual "visual_style"; style must come from the medium's Visual style / Style sheet declaration.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'shot',
            primaryFacet: 'visual_style',
          },
          howToFix: `Remove manual "visual_style" from Shot "${cardId}" and let the declared medium's Style sheet supply style.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: 'visual_style', suggestedValueHint: shot.visual_style },
          ],
        }),
      );
    }

    const gradeSoundBleed = findMatchingFacet(shot, ['shotProse', 'prose', 'actionProse', 'composition', 'notes'], COLOR_OR_SOUND_IN_SHOT_RE);
    if (gradeSoundBleed) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:grade_sound_in_shot:${cardId}`,
          code: 'grade_or_sound_in_shot',
          message: `Shot card "${cardId}" field "${gradeSoundBleed.facet}" restates color grade or sound score ("${gradeSoundBleed.match}"); Color and Sound cards own those axes.`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'shot',
            primaryFacet: gradeSoundBleed.facet,
          },
          howToFix: `Remove grade/score restatement ("${gradeSoundBleed.match}") from Shot "${cardId}" and link Color/Sound cards instead.`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: gradeSoundBleed.facet, suggestedValueHint: gradeSoundBleed.match },
          ],
        }),
      );
    }

    const cont = shot.continuity ?? shot.continuityMode;
    const contFrom = shot.continues_from ?? shot.continuesFrom;
    if ((cont === 'continues' || cont === 'closes') && !contFrom) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:missing_continues_from:${cardId}`,
          code: 'invalid_shot_continuity_link',
          message: `Shot "${cardId}" has continuity "${cont}" but is missing "continues_from".`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'shot',
            primaryFacet: 'continues_from',
          },
          howToFix: `Set "continues_from" on Shot "${cardId}" to the immediately preceding shot link in its continuity chain.`,
          suggestedPatches: [
            { operation: 'add', cardId, facet: 'continues_from', suggestedValueHint: '@previous_shot' },
          ],
        }),
      );
    } else if ((cont === 'standalone' || cont === 'opens') && contFrom) {
      alerts.push(
        buildConflictAlert({
          projectId,
          alertId: `alert:unexpected_continues_from:${cardId}`,
          code: 'invalid_shot_continuity_link',
          message: `Shot "${cardId}" has continuity "${cont}" and must not carry "continues_from" ("${contFrom}").`,
          whereToFix: {
            primaryCardId: cardId,
            primaryCardType: 'shot',
            primaryFacet: 'continues_from',
          },
          howToFix: `Remove "continues_from" on "${cont}" Shot "${cardId}" or switch continuity to "continues".`,
          suggestedPatches: [
            { operation: 'remove', cardId, facet: 'continues_from', suggestedValueHint: contFrom },
          ],
        }),
      );
    }
  }
  return alerts;
}

/**
 * Full orthogonal card axis validator across:
 * `visual_style` / `style_sheet`, `layout` (mood bleed, symmetric openings, acyclic `within`),
 * `movement`, `performance`, `color`, `sound`, `wardrobe` vs `state`, and `shot`.
 *
 * Always returns `{ valid, ok, axesChecked, alerts }` where every alert conforms to
 * `contract.conflict_alert/1` (`blocking: false`, `whereToFix`, `howToFix`, `suggestedPatches`).
 *
 * @param {Record<string, unknown>} [input]
 */
export function validateOrthogonalCards(input = {}) {
  const projectId = typeof input.projectId === 'string' && input.projectId.trim() ? input.projectId.trim() : 'proj_default';
  const styleSheetApproved = input.styleSheetApproved !== false;

  const wardrobeCards = [
    ...(Array.isArray(input.wardrobeCards) ? input.wardrobeCards : []),
    ...(input.wardrobe ? [input.wardrobe] : []),
  ];
  const stateCards = [
    ...(Array.isArray(input.stateCards) ? input.stateCards : []),
    ...(input.state ? [input.state] : []),
  ];
  const shotCards = [
    ...(Array.isArray(input.shotCards) ? input.shotCards : []),
    ...(input.shot ? [input.shot] : []),
  ];
  const layoutCards = [
    ...(Array.isArray(input.layoutCards) ? input.layoutCards : []),
    ...(input.layout ? [input.layout] : []),
  ];
  const movementCards = [
    ...(Array.isArray(input.movementCards) ? input.movementCards : []),
    ...(input.movement ? [input.movement] : []),
  ];
  const performanceCards = [
    ...(Array.isArray(input.performanceCards) ? input.performanceCards : []),
    ...(input.performance ? [input.performance] : []),
  ];
  const colorCards = [
    ...(Array.isArray(input.colorCards) ? input.colorCards : []),
    ...(input.color ? [input.color] : []),
  ];
  const soundCards = [
    ...(Array.isArray(input.soundCards) ? input.soundCards : []),
    ...(input.sound ? [input.sound] : []),
  ];
  const styleSheetCards = [
    ...(Array.isArray(input.styleSheetCards) ? input.styleSheetCards : []),
    ...(input.styleSheet ? [input.styleSheet] : []),
  ];

  const baseAlerts = detectPromptAndWardrobeConflicts({
    wardrobeCards,
    stateCards,
    shotCards,
    shotProse: input.shotProse,
    shotCardId: input.shotCardId,
    inclusions: input.inclusions,
    exclusions: input.exclusions,
    cardId: input.cardId,
    cardType: input.cardType,
    styleSheetApproved,
  }).map((a) => ({ ...a, projectId }));

  const { alerts: layoutAlerts, layoutByOwner } = validateLayoutAxis(layoutCards, projectId);
  const movementAlerts = validateMovementAxis(movementCards, layoutByOwner, projectId);
  const performanceAlerts = validatePerformanceAxis(performanceCards, projectId);
  const colorSoundAlerts = validateColorAndSoundAxes(colorCards, soundCards, projectId);
  const wardrobeStateStyleAlerts = validateWardrobeStateAndStyleAxes(
    wardrobeCards,
    stateCards,
    styleSheetCards,
    projectId,
  );
  const shotExtraAlerts = validateShotAxisExtras(shotCards, projectId);

  const rawAlerts = [
    ...baseAlerts,
    ...layoutAlerts,
    ...movementAlerts,
    ...performanceAlerts,
    ...colorSoundAlerts,
    ...wardrobeStateStyleAlerts,
    ...shotExtraAlerts,
  ];

  // Deduplicate by alertId
  const seen = new Set();
  const alerts = [];
  for (const a of rawAlerts) {
    if (seen.has(a.alertId)) continue;
    seen.add(a.alertId);
    alerts.push(a);
  }

  return {
    valid: alerts.length === 0,
    ok: alerts.length === 0,
    axesChecked: [...ORTHOGONAL_CARD_AXES],
    alerts,
  };
}
