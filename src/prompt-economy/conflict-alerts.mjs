import { inspectImageOverTextProse } from './compiler.mjs';

export const CONFLICT_ALERT_CONTRACT = 'contract.conflict_alert/1';

const SLEEVELESS_WARDROBE_RE =
  /\b(?:sleeveless|strapless|tank\s+top|camisole|halter(?:neck)?|tube\s+top|spaghetti\s+strap(?:s)?|off[- ]the[- ]shoulder|no\s+sleeves)\b/i;

const SLEEVE_WEAR_RE =
  /\b(?:sleeve_tear|torn_sleeve|ripped_sleeve|frayed_cuff|rolled_sleeves|missing_sleeve|scorched_sleeve|stained_cuff|(?:torn|ripped|frayed|stained|scorched|rolled(?:\s+up)?|missing|bloodied|muddy)\s+(?:left\s+|right\s+)?sleeves?|(?:sleeve|cuff)\s+(?:tear|rip|fray|stain|scorch))\b/i;

const EXCLUSION_PREFIX_RE = /^(?:no|without|avoid|exclude|excluding|never)\s+/i;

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
    code,
    severity: params.severity ?? 'gentle',
    blocking: false,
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
