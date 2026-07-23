/**
 * Deterministic brief contracts for broad, camera-ready worlds.
 *
 * These contracts intentionally use only catalog codes that are present in the
 * canonical registry. They give the model practical location programs while
 * also giving the local quality gate objective coverage targets.
 */

export const PROP_FAMILIES = Object.freeze([
  Object.freeze({ id: 'seating', codes: Object.freeze(['ch', 'sf', 'bn', 'bs', 'bt']) }),
  Object.freeze({ id: 'work-dining', codes: Object.freeze(['tb', 'dk', 'et', 'ct', 'is', 'cn']) }),
  Object.freeze({ id: 'storage-display', codes: Object.freeze(['sh', 'cb', 'bs', 'bk', 'crt', 'vat']) }),
  Object.freeze({ id: 'lighting-electrical', codes: Object.freeze(['fl', 'tl', 'lt', 'tv', 'tel', 'lp']) }),
  Object.freeze({ id: 'food-service', codes: Object.freeze(['sk', 'ks', 'fr', 'mw', 'dw', 'cup', 'plt', 'jug']) }),
  Object.freeze({ id: 'sanitation-utility', codes: Object.freeze(['ba', 'sv', 'wm', 'dy', 'tc']) }),
  Object.freeze({ id: 'landscape-rest', codes: Object.freeze(['tr', 'bu', 'fbd', 'bn', 'bb', 'rk']) }),
  Object.freeze({ id: 'wayfinding-safety', codes: Object.freeze(['sn', 'hy', 'tf', 'zeb', 'sid', 'fn']) }),
  Object.freeze({ id: 'mobility-service', codes: Object.freeze(['cr', 'tk', 'vn', 'bus', 'bc', 'mc', 'lot', 'hub', 'aw']) }),
]);

export const LOCATION_PROGRAMS = Object.freeze([
  Object.freeze({
    id: 'residential',
    mention: /\b(?:apartment|cabin|cottage|home|house|residence|villa)\b/u,
    families: Object.freeze(['seating', 'work-dining', 'storage-display', 'lighting-electrical', 'food-service', 'sanitation-utility']),
  }),
  Object.freeze({
    id: 'retail-market',
    mention: /\b(?:barber(?:shop)?|grocer(?:y|ies)|market|restaurant|shop|store|supermarket)\b/u,
    families: Object.freeze(['seating', 'work-dining', 'storage-display', 'lighting-electrical', 'sanitation-utility']),
  }),
  Object.freeze({
    id: 'work-industrial',
    mention: /\b(?:equipment[ -]?yard|factory|garage|industrial|laborator(?:y|ies)|office|outpost|service[ -]?station|warehouse|workshop)\b/u,
    families: Object.freeze(['work-dining', 'storage-display', 'lighting-electrical', 'sanitation-utility', 'mobility-service']),
  }),
  Object.freeze({
    id: 'civic-public',
    mention: /\b(?:campus|civic|courtyard|library|museum|park|plaza|school|square|training[ -]?retreat)\b/u,
    families: Object.freeze(['seating', 'lighting-electrical', 'landscape-rest', 'wayfinding-safety', 'sanitation-utility']),
  }),
  Object.freeze({
    id: 'travel-transit',
    mention: /\b(?:airport|bus[ -]?(?:depot|station|stop)|harbou?r|highway|parking|rail(?:way)?|roadside|station|transit|transport)\b/u,
    families: Object.freeze(['mobility-service', 'wayfinding-safety', 'lighting-electrical', 'seating', 'sanitation-utility']),
  }),
]);

export const MATERIAL_TERMS = Object.freeze([
  Object.freeze({ code: 'wd', mention: /\b(?:timber|wood|wooden)\b/u }),
  Object.freeze({ code: 'mt', mention: /\b(?:metal|metallic|steel)\b/u }),
  Object.freeze({ code: 'gl', mention: /\bglass\b/u }),
  Object.freeze({ code: 'br', mention: /\b(?:brick|masonry)\b/u }),
  Object.freeze({ code: 'cc', mention: /\b(?:cement|concrete)\b/u }),
  Object.freeze({ code: 'fb', mention: /\b(?:fabric|textile|upholster(?:ed|y))\b/u }),
]);

export const TRAVEL_MENTION = /\b(?:arterial|bridge|bus|collector|commute|crosswalk|drive|highway|intersection|lane|parking|path|rail|road|route|sidewalk|street|traffic|transit|transport|travel)\b/u;
export const DEEP_DETAIL_MENTION = /\b(?:accurate|complete|deep|detailed|fully[ -]?(?:furnished|realized)|functional|large[ -]?scope|multi[ -]?location|numerous[ -]+props?|props?[ -]+throughout|realistic)\b/u;

export function inferWorldFidelityRequirements(text) {
  const locationPrograms = LOCATION_PROGRAMS.filter((program) => program.mention.test(text));
  const deepDetail = DEEP_DETAIL_MENTION.test(text);
  const largeScope = /\b(?:campus|city|districts?|large[ -]?scope|multi[ -]?location|region|settlement|town|travel between|village|world)\b/u.test(text)
    || locationPrograms.length >= 3;
  const travel = TRAVEL_MENTION.test(text);
  const materialCodes = MATERIAL_TERMS.filter((item) => item.mention.test(text)).map((item) => item.code);
  return Object.freeze({
    deepDetail,
    largeScope,
    travel,
    locationPrograms: Object.freeze(locationPrograms),
    minimumPropFamilies: deepDetail ? (largeScope ? 6 : 3) : 0,
    minimumFamiliesPerLocation: deepDetail && locationPrograms.length ? 2 : 0,
    minimumInfrastructureTypes: travel && (deepDetail || largeScope) ? 3 : 0,
    minimumRoads: travel && largeScope ? 4 : 0,
    materialCodes: Object.freeze(materialCodes),
  });
}

export function familyIdsForCodes(codes) {
  const present = new Set(codes);
  return PROP_FAMILIES.filter((family) => family.codes.some((code) => present.has(code))).map((family) => family.id);
}
