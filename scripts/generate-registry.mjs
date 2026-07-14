import { readFile, writeFile } from 'node:fs/promises';
import { PROMPT_REGISTRY_CONFIG } from '../src/prompt/registry-config.mjs';

const outputUrl = new URL('../spec/spatiallang-core.registry.json', import.meta.url);

const colors = {
  primitive: '#7e91d8',
  interior: '#b88762',
  architecture: '#c7b28c',
  exterior: '#8aa2ad',
  vehicle: '#d9706c',
  nature: '#5f9b68',
  actor: '#ef8f6b',
  light: '#f2cf70',
  prop: '#9aa4b2',
};

const rows = [
  // Seven primitive forms from the corrected design map.
  ['cu', 'primitive.cube', 'primitive', 'primitive', [1, 1, 1], []],
  ['bx', 'primitive.box', 'primitive', 'primitive', [2, 1, 1], []],
  ['pl', 'primitive.pillar', 'primitive', 'primitive', [0.5, 3, 0.5], ['ANCHOR']],
  ['sp', 'primitive.sphere', 'primitive', 'primitive', [1, 1, 1], []],
  ['py', 'primitive.pyramid', 'primitive', 'primitive', [1, 1, 1], ['ANCHOR']],
  ['cp', 'primitive.disk', 'primitive', 'primitive', [1, 0.05, 1], ['SURF']],
  ['st', 'primitive.strip', 'primitive', 'primitive', [1, 0.05, 10], ['SURF']],

  // Tier A: every code explicitly enumerated by the corrected map.
  ['ch', 'mesh.furniture.chair', 'A', 'interior', [0.6, 0.9, 0.6], ['SIT']],
  ['tb', 'mesh.furniture.table', 'A', 'interior', [1.6, 0.75, 0.9], ['SURF']],
  ['dk', 'mesh.furniture.desk', 'A', 'interior', [1.4, 0.75, 0.7], ['SURF']],
  ['bd', 'mesh.furniture.bed', 'A', 'interior', [2, 0.55, 1.5], ['LAY', 'SURF']],
  ['et', 'mesh.furniture.end_table', 'A', 'interior', [0.55, 0.55, 0.55], ['SURF']],
  ['sh', 'mesh.storage.shelf', 'A', 'interior', [1.2, 1.8, 0.4], ['SURF', 'CONT']],
  ['cb', 'mesh.storage.cabinet', 'A', 'interior', [1.2, 1, 0.5], ['SURF', 'CONT']],
  ['cn', 'mesh.furniture.counter', 'A', 'interior', [1.8, 0.95, 0.7], ['SURF']],
  ['sk', 'mesh.fixture.sink', 'A', 'interior', [0.7, 0.9, 0.55], ['SURF']],
  ['ks', 'mesh.fixture.kitchen_sink', 'A', 'interior', [1.2, 0.9, 0.65], ['SURF']],
  ['tl', 'mesh.fixture.toilet', 'A', 'interior', [0.7, 0.8, 0.7], ['SIT']],
  ['fr', 'mesh.appliance.refrigerator', 'A', 'interior', [0.9, 1.9, 0.85], ['CONT']],
  ['dr', 'mesh.architecture.door', 'A', 'architecture', [1, 2.1, 0.15], ['PORTAL', 'ANCHOR']],
  ['wd', 'mesh.architecture.window', 'A', 'architecture', [1.2, 1.1, 0.1], ['ANCHOR']],
  ['sr', 'module.building.stair', 'A', 'architecture', [1.2, 1, 2.5], ['PORTAL']],
  ['hw', 'module.building.hallway', 'A', 'architecture', [2, 0.12, 5], ['PORTAL']],
  ['rm', 'module.building.room', 'A', 'architecture', [4, 0.12, 4], ['ANCHOR']],
  ['sg', 'prefab.architecture.stage', 'A', 'architecture', [6, 0.6, 4], ['SURF', 'ANCHOR']],
  ['hs', 'prefab.building.house', 'A', 'exterior', [10, 5, 8], ['ANCHOR']],
  ['sy', 'prefab.building.skyscraper', 'A', 'exterior', [10, 28, 10], ['ANCHOR']],
  ['bl', 'module.building.balcony', 'A', 'architecture', [3, 0.2, 1.5], ['SURF', 'PORTAL']],
  ['fe', 'module.building.fire_escape', 'A', 'architecture', [1.2, 3, 0.8], ['PORTAL']],
  ['ya', 'module.site.yard', 'A', 'exterior', [8, 0.05, 8], ['SURF', 'ANCHOR']],
  ['fn', 'mesh.architecture.fence', 'A', 'exterior', [2, 1.2, 0.08], ['ANCHOR']],
  ['rl', 'mesh.architecture.railing', 'A', 'architecture', [2, 1, 0.08], ['ANCHOR']],
  ['lp', 'mesh.fixture.lamp_post', 'A', 'light', [0.25, 4.2, 0.25], ['LIT', 'ANCHOR']],
  ['rd', 'module.city.road', 'A', 'exterior', [6, 0.08, 18], ['SURF']],
  ['pz', 'module.city.plaza', 'A', 'exterior', [12, 0.08, 12], ['SURF', 'ANCHOR']],
  ['ml', 'prefab.city.mall', 'A', 'exterior', [24, 8, 16], ['ANCHOR']],
  ['gs', 'prefab.city.gas_station', 'A', 'exterior', [14, 5, 10], ['ANCHOR']],
  ['cab', 'prefab.building.shack', 'A', 'exterior', [5, 3, 4], ['ANCHOR']],
  ['tr', 'mesh.vegetation.tree', 'A', 'nature', [1.5, 5.5, 1.5], ['ANCHOR']],
  ['bu', 'mesh.vegetation.bush', 'A', 'nature', [1.5, 1.2, 1.5], ['ANCHOR']],
  ['mq', 'mesh.actor.mannequin_prop', 'A', 'actor', [0.6, 1.9, 0.4], ['ANCHOR']],
  ['cr', 'mesh.vehicle.car', 'A', 'vehicle', [4.2, 1.5, 1.8], ['ANCHOR']],
  ['tk', 'mesh.vehicle.truck', 'A', 'vehicle', [6.5, 2.5, 2.4], ['ANCHOR']],
  ['pn', 'mesh.vehicle.aircraft', 'A', 'vehicle', [8, 2, 8], ['ANCHOR']],

  // Tier B structural shell.
  ['wl', 'mesh.architecture.wall_segment', 'B', 'architecture', [3, 2.8, 0.15], ['ANCHOR']],
  ['pad', 'mesh.architecture.floor_slab', 'B', 'architecture', [4, 0.12, 4], ['SURF']],
  ['cov', 'mesh.architecture.ceiling', 'B', 'architecture', [4, 0.12, 4], ['ANCHOR']],
  ['rf', 'mesh.architecture.roof', 'B', 'architecture', [5, 0.3, 5], ['ANCHOR']],
  ['gt', 'mesh.architecture.gate', 'B', 'architecture', [2.5, 2, 0.15], ['PORTAL']],
  ['gd', 'mesh.architecture.garage_door', 'B', 'architecture', [3, 2.4, 0.15], ['PORTAL']],
  ['cm', 'mesh.architecture.column', 'B', 'architecture', [0.45, 3, 0.45], ['ANCHOR']],
  ['rp', 'mesh.architecture.ramp', 'B', 'architecture', [2, 0.4, 4], ['SURF', 'PORTAL']],
  ['ld', 'mesh.architecture.ladder', 'B', 'architecture', [0.7, 3, 0.15], ['PORTAL']],
  ['el', 'module.building.elevator', 'B', 'architecture', [2, 2.5, 2], ['PORTAL']],
  ['bg', 'mesh.architecture.bridge', 'B', 'architecture', [8, 0.5, 3], ['SURF', 'PORTAL']],
  ['scf', 'mesh.architecture.scaffold', 'B', 'architecture', [3, 3, 1.2], ['SURF']],
  ['cat', 'mesh.architecture.catwalk', 'B', 'architecture', [4, 0.25, 1], ['SURF', 'PORTAL']],
  ['cur', 'mesh.architecture.curtain', 'B', 'architecture', [2, 2.4, 0.05], ['PORTAL']],

  // Tier B furniture, appliances, storage, and electronics.
  ['sf', 'mesh.furniture.sofa', 'B', 'interior', [2.1, 0.9, 0.9], ['SIT', 'LAY']],
  ['ac', 'mesh.furniture.armchair', 'B', 'interior', [0.9, 0.95, 0.9], ['SIT']],
  ['bn', 'mesh.furniture.bench', 'B', 'interior', [1.8, 0.8, 0.6], ['SIT']],
  ['bs', 'mesh.furniture.barstool', 'B', 'interior', [0.45, 1, 0.45], ['SIT']],
  ['bo', 'mesh.furniture.booth', 'B', 'interior', [1.8, 1.1, 1], ['SIT']],
  ['bt', 'mesh.fixture.bathtub', 'B', 'interior', [1.7, 0.65, 0.75], ['LAY']],
  ['ct', 'mesh.furniture.coffee_table', 'B', 'interior', [1.2, 0.45, 0.7], ['SURF']],
  ['is', 'mesh.furniture.kitchen_island', 'B', 'interior', [2, 0.95, 0.9], ['SURF']],
  ['ba', 'mesh.furniture.bar_counter', 'B', 'interior', [2.4, 1.05, 0.7], ['SURF']],
  ['sv', 'mesh.appliance.stove_oven', 'B', 'interior', [0.8, 0.95, 0.7], ['SURF']],
  ['mw', 'mesh.appliance.microwave', 'B', 'interior', [0.55, 0.35, 0.4], ['CONT']],
  ['dw', 'mesh.appliance.dishwasher', 'B', 'interior', [0.6, 0.85, 0.6], ['CONT']],
  ['wm', 'mesh.appliance.washer', 'B', 'interior', [0.65, 0.9, 0.65], ['CONT']],
  ['dy', 'mesh.appliance.dryer', 'B', 'interior', [0.65, 0.9, 0.65], ['CONT']],
  ['ds', 'mesh.storage.dresser', 'B', 'interior', [1.4, 0.9, 0.55], ['SURF', 'CONT']],
  ['wr', 'mesh.storage.wardrobe', 'B', 'interior', [1.4, 2, 0.65], ['CONT']],
  ['mr', 'mesh.fixture.mirror', 'B', 'interior', [0.9, 1.4, 0.08], ['ANCHOR']],
  ['sw', 'mesh.fixture.shower', 'B', 'interior', [1, 2.2, 1], ['PORTAL']],
  ['tv', 'mesh.electronics.television', 'B', 'interior', [1.3, 0.8, 0.12], ['ANCHOR']],
  ['mn', 'mesh.electronics.monitor', 'B', 'interior', [0.65, 0.45, 0.12], ['ANCHOR']],
  ['lt', 'mesh.electronics.laptop', 'B', 'interior', [0.35, 0.04, 0.25], ['HOLD', 'SURF']],

  // Tier B hand props.
  ['cup', 'prop.container.cup', 'B', 'prop', [0.1, 0.12, 0.1], ['HOLD']],
  ['plt', 'prop.tableware.plate', 'B', 'prop', [0.25, 0.03, 0.25], ['HOLD', 'SURF']],
  ['jug', 'prop.container.bottle', 'B', 'prop', [0.1, 0.28, 0.1], ['HOLD']],
  ['bk', 'prop.media.book', 'B', 'prop', [0.18, 0.04, 0.25], ['HOLD', 'SURF']],
  ['tel', 'prop.electronics.phone', 'B', 'prop', [0.08, 0.02, 0.16], ['HOLD']],
  ['bag', 'prop.container.bag', 'B', 'prop', [0.45, 0.55, 0.2], ['HOLD', 'CONT']],
  ['crt', 'prop.container.crate', 'B', 'prop', [0.8, 0.8, 0.8], ['CONT', 'SURF']],
  ['vat', 'prop.container.barrel', 'B', 'prop', [0.65, 1, 0.65], ['SURF']],
  ['gun', 'prop.weapon.generic', 'B', 'prop', [0.1, 0.1, 0.8], ['HOLD']],

  // Tier B lighting and urban dressing.
  ['cl', 'mesh.light.ceiling', 'B', 'light', [0.45, 0.12, 0.45], ['LIT']],
  ['fl', 'mesh.light.floor_lamp', 'B', 'light', [0.4, 1.6, 0.4], ['LIT']],
  ['sc', 'mesh.light.sconce', 'B', 'light', [0.25, 0.35, 0.15], ['LIT']],
  ['tf', 'mesh.light.traffic', 'B', 'light', [0.35, 3.2, 0.35], ['LIT', 'ANCHOR']],
  ['ns', 'mesh.light.neon_sign', 'B', 'light', [1.8, 0.7, 0.12], ['LIT', 'ANCHOR']],
  ['sid', 'mesh.urban.sidewalk', 'B', 'exterior', [2, 0.12, 8], ['SURF']],
  ['zeb', 'mesh.urban.crosswalk', 'B', 'exterior', [4, 0.03, 3], ['SURF']],
  ['lot', 'mesh.urban.parking_lot', 'B', 'exterior', [12, 0.05, 10], ['SURF']],
  ['tc', 'mesh.urban.trash_can', 'B', 'exterior', [0.5, 0.8, 0.5], ['CONT']],
  ['hub', 'mesh.urban.bus_stop', 'B', 'exterior', [3, 2.5, 1.2], ['ANCHOR']],
  ['hy', 'mesh.urban.hydrant', 'B', 'exterior', [0.35, 0.7, 0.35], ['ANCHOR']],
  ['sn', 'mesh.urban.sign', 'B', 'exterior', [0.7, 2, 0.15], ['ANCHOR']],
  ['bb', 'mesh.urban.billboard', 'B', 'exterior', [5, 3.5, 0.4], ['ANCHOR']],
  ['aw', 'mesh.urban.awning', 'B', 'exterior', [2.5, 0.25, 1.2], ['ANCHOR']],
  ['dm', 'mesh.urban.dumpster', 'B', 'exterior', [1.8, 1.2, 1], ['CONT']],

  // Tier B nature and vehicles.
  ['rk', 'mesh.terrain.rock', 'B', 'nature', [1.2, 0.9, 1], ['ANCHOR']],
  ['hl', 'mesh.terrain.hill', 'B', 'nature', [8, 3, 8], ['SURF', 'ANCHOR']],
  ['wt', 'mesh.terrain.water_plane', 'B', 'nature', [10, 0.03, 10], ['SURF']],
  ['cf', 'mesh.terrain.cliff', 'B', 'nature', [6, 5, 2], ['ANCHOR']],
  ['gp', 'mesh.terrain.grass_patch', 'B', 'nature', [2, 0.03, 2], ['SURF']],
  ['lg', 'mesh.terrain.log', 'B', 'nature', [0.5, 0.5, 2.4], ['SURF']],
  ['fbd', 'mesh.terrain.flowerbed', 'B', 'nature', [2, 0.2, 1], ['SURF']],
  ['bus', 'mesh.vehicle.bus', 'B', 'vehicle', [10, 3.2, 2.5], ['ANCHOR']],
  ['vn', 'mesh.vehicle.van', 'B', 'vehicle', [5, 2.2, 2], ['ANCHOR']],
  ['mc', 'mesh.vehicle.motorcycle', 'B', 'vehicle', [2.1, 1.2, 0.7], ['ANCHOR']],
  ['bc', 'mesh.vehicle.bicycle', 'B', 'vehicle', [1.8, 1.2, 0.5], ['ANCHOR']],
  ['boa', 'mesh.vehicle.boat', 'B', 'vehicle', [5, 1.5, 2], ['ANCHOR']],
  ['hc', 'mesh.vehicle.helicopter', 'B', 'vehicle', [8, 3, 8], ['ANCHOR']],
  ['tn', 'mesh.vehicle.train', 'B', 'vehicle', [14, 3.5, 3], ['ANCHOR']],
];

function kindFor(id) {
  if (id.startsWith('primitive.')) return 'primitive';
  if (id.startsWith('module.')) return 'module';
  if (id.startsWith('prefab.')) return 'prefab';
  if (id.startsWith('prop.')) return 'prop';
  return 'static_mesh';
}

function shapeFor(id, category) {
  if (id === 'primitive.sphere' || id.includes('.rock') || id.includes('.hill')) return 'sphere';
  if (id === 'primitive.pyramid') return 'cone';
  if (id === 'primitive.pillar' || id.includes('lamp_post') || id.includes('hydrant') || id.includes('barrel')) return 'cylinder';
  if (id === 'primitive.disk') return 'cylinder';
  if (category === 'nature' && id.includes('tree')) return 'tree';
  return 'box';
}

const WALL_MOUNT_CODES = new Set(['dr', 'wd', 'wl', 'gt', 'gd', 'mr', 'sc', 'bb', 'aw']);
const CEILING_MOUNT_CODES = new Set(['cl', 'cov']);
const CORNER_CODES = new Set(['sh', 'cb', 'cn', 'tl', 'fr', 'ds', 'wr', 'sv', 'dw', 'wm', 'dy']);

function placementFor(code, category, size, affordances) {
  const mount = CEILING_MOUNT_CODES.has(code) ? 'ceiling' : WALL_MOUNT_CODES.has(code) ? 'wall' : 'floor';
  const portal = affordances.includes('PORTAL');
  const interactive = affordances.some((tag) => ['SIT', 'LAY', 'SURF', 'CONT'].includes(tag));
  return {
    footprint: [size[0], size[2]],
    frontClearance: [Math.max(0.25, size[0]), portal ? 1 : interactive ? 0.75 : 0.25],
    mount,
    wallAffinity: mount === 'wall' ? 1 : ['interior', 'architecture'].includes(category) ? 0.65 : 0.1,
    cornerAffinity: CORNER_CODES.has(code) ? 0.8 : category === 'interior' ? 0.25 : 0.05,
    orient: affordances.includes('SURF') ? 'surface' : category === 'prop' ? 'seeded' : 'front',
  };
}

function anchorSetsFor(code) {
  if (code === 'cr') {
    return [
      { name: 'st1', position: [-0.65, 0.45, 0.45], affordances: ['SIT'] },
      { name: 'st2', position: [0.65, 0.45, 0.45], affordances: ['SIT'] },
      { name: 'st3', position: [-0.65, 0.45, -0.55], affordances: ['SIT'] },
      { name: 'st4', position: [0.65, 0.45, -0.55], affordances: ['SIT'] },
    ];
  }
  if (code === 'tk') {
    return [
      { name: 'st1', position: [-0.55, 0.7, 1.25], affordances: ['SIT'] },
      { name: 'st2', position: [0.55, 0.7, 1.25], affordances: ['SIT'] },
      { name: 'bed', position: [0, 0.9, -1.4], affordances: ['SURF', 'LAY'] },
    ];
  }
  if (code === 'mc') return [{ name: 'st1', position: [0, 0.75, 0], affordances: ['SIT'] }];
  if (code === 'ld') {
    return Array.from({ length: 5 }, (_, index) => ({
      name: 'rg' + (index + 1),
      position: [0, 0.45 + index * 0.5, 0],
      affordances: ['PORTAL'],
    }));
  }
  return [];
}

const entries = rows.map(([code, id, tier, category, size, affordances]) => ({
  code,
  id,
  kind: kindFor(id),
  tier,
  category,
  contexts: ['world'],
  affordances,
  placement: placementFor(code, category, size, affordances),
  anchorSets: anchorSetsFor(code),
  semantics: 'Place ' + id.split('.').at(-1).replaceAll('_', ' ') + ' using the active execution-profile binding.',
  preview: {
    shape: shapeFor(id, category),
    size,
    color: colors[category] ?? colors.prop,
  },
}));

const registry = {
  $schema: 'urn:spatiallang:schema:registry:0.1.1',
  format: 'spatiallang-registry',
  formatVersion: '0.1.1',
  id: 'spatiallang.core',
  version: '3.8.0',
  languageMajor: 3,
  wireRevision: '0.1.1',
  status: 'published',
  alphabet: 'ascii-lowercase-mnemonic',
  description: 'Published SpatialLang v3.8 canonical registry. Wire revision 0.1.1 remains accepted, with pre-freeze fragmented mnemonics preserved as parser aliases.',
  statements: [
    ['W', 'world', 'World header'],
    ['P', 'place', 'Explicit placement'],
    ['R', 'rule', 'PCG rule activation'],
    ['L', 'relation', 'Entity relation'],
    ['C', 'cast', 'Named key-cast spawn'],
    ['X', 'extras', 'Low-weight extras spawn'],
    ['A', 'act', 'Frozen act frame'],
    ['K', 'camera', 'Camera shot'],
    ['M', 'material', 'Material override'],
    ['D', 'delta', 'Existing-world delta'],
    ['Q', 'query', 'Spatial-engine query'],
    ['E', 'error', 'Engine repair diagnostic'],
  ].map(([prefix, id, semantics]) => ({ prefix, id: 'statement.' + id, semantics })),
  materials: [
    ['wd', 'wood', '#9b704b'],
    ['mt', 'metal', '#89939d'],
    ['gl', 'glass', '#8fc5d7'],
    ['br', 'brick', '#a55d4d'],
    ['cc', 'concrete', '#9a9a91'],
    ['fb', 'fabric', '#967da8'],
  ].map(([code, name, color]) => ({ code, id: 'material.' + name, color })),
  relations: [
    ['face', 'relation.actor.head_facing', 'ANCHOR'],
    ['on', 'relation.actor.standing_on', 'SURF'],
    ['sit', 'relation.actor.sitting_on', 'SIT'],
    ['lay', 'relation.actor.lying_on', 'LAY'],
    ['kne', 'relation.actor.kneeling_on', 'SURF'],
    ['gra', 'relation.actor.grabbing', 'HOLD'],
    ['adj', 'relation.spatial.adjoined', null],
    ['sep', 'relation.spatial.separated', null],
    ['dep', 'relation.solve.dependency', null],
  ].map(([code, id, targetAffordance]) => ({ code, id, targetAffordance })),
  poses: [
    ['sit', 'pose.actor.sitting'],
    ['run', 'pose.actor.running'],
    ['walk', 'pose.actor.walking'],
    ['lean', 'pose.actor.leaning'],
    ['idle', 'pose.actor.idle'],
    ['gst', 'pose.actor.gesture'],
    ['war', 'pose.actor.combat'],
  ].map(([code, id]) => ({ code, id })),
  cameras: [
    ['wide', 'camera.shot.wide'],
    ['close', 'camera.shot.close'],
    ['low', 'camera.shot.low'],
    ['high', 'camera.shot.high'],
    ['orbit', 'camera.shot.orbit'],
    ['cut', 'camera.shot.cutaway'],
    ['auto', 'camera.shot.auto'],
  ].map(([code, id]) => ({ code, id })),
  rules: [
    { code: 'hs', id: 'rule.building.shared', semantics: 'Generate a deterministic shared building from declared room modules and story count.', version: '1.0.0', kind: 'building', shellCode: 'hs', mandatoryModifier: 'rm' },
    { code: 'city', id: 'rule.city.settlement', semantics: 'Legacy settlement alias using declared counts or population-derived stock, bounded far district fill, and optional morphology.', version: '1.0.0', kind: 'settlement', shellCode: 'pz', mandatoryModifier: 'pop' },
    { code: 'stl', id: 'assembly.settlement.population', semantics: 'Generate a deterministic population-derived settlement with disclosure, shell LOD, bounded far district fill, and optional morphology.', version: '1.0.0', kind: 'settlement', shellCode: 'pz', mandatoryModifier: 'pop' },
    { code: 'path', id: 'rule.path.spline', semantics: 'Generate a deterministic precedence-aware path or channel.', version: '1.0.0', kind: 'network', shellCode: 'rd', mandatoryModifier: null },
    { code: 'rom', id: 'assembly.room.furnished', semantics: 'Generate one hermetic typed room and its anchor-first interior fill.', version: '1.0.0', kind: 'room', shellCode: 'rm', mandatoryModifier: 'type' },
    { code: 'sty', id: 'assembly.story.rooms', semantics: 'Generate one building story with a deterministic room graph.', version: '1.0.0', kind: 'story', shellCode: 'pad', mandatoryModifier: 'rm' },
    { code: 'din', id: 'assembly.arrangement.dining', semantics: 'Generate a dining table with four tucked chairs.', version: '1.0.0', kind: 'arrangement', shellCode: 'tb', mandatoryModifier: null },
    { code: 'bed', id: 'assembly.arrangement.bed_set', semantics: 'Generate a bed with paired end tables.', version: '1.0.0', kind: 'arrangement', shellCode: 'bd', mandatoryModifier: null },
    { code: 'stv', id: 'assembly.arrangement.sofa_tv', semantics: 'Generate a sofa and television facing pair.', version: '1.0.0', kind: 'arrangement', shellCode: 'sf', mandatoryModifier: null },
    { code: 'bus', id: 'assembly.vehicle.bus', semantics: 'Generate a bus shell with a deterministic rows-based mobile interior.', version: '1.0.0', kind: 'vehicle', shellCode: 'bus', mandatoryModifier: 'rows' },
    { code: 'pn', id: 'assembly.vehicle.plane', semantics: 'Generate an aircraft shell with a deterministic rows-based mobile interior.', version: '1.0.0', kind: 'vehicle', shellCode: 'pn', mandatoryModifier: 'rows' },
    { code: 'boa', id: 'assembly.vehicle.boat', semantics: 'Generate a boat shell with a deterministic seats-based mobile interior.', version: '1.0.0', kind: 'vehicle', shellCode: 'boa', mandatoryModifier: 'seats' },
    { code: 'tn', id: 'assembly.vehicle.train', semantics: 'Generate a train shell with a deterministic rows-based mobile interior.', version: '1.0.0', kind: 'vehicle', shellCode: 'tn', mandatoryModifier: 'rows' },
  ],
  entries,
  prompt: PROMPT_REGISTRY_CONFIG,
};

const codeSet = new Set();
const idSet = new Set();
for (const entry of entries) {
  if (!/^[a-z][a-z0-9]{1,2}$/u.test(entry.code)) throw new Error('Invalid code ' + entry.code);
  if (codeSet.has(entry.code)) throw new Error('Duplicate code ' + entry.code);
  if (idSet.has(entry.id)) throw new Error('Duplicate semantic ID ' + entry.id);
  codeSet.add(entry.code);
  idSet.add(entry.id);
}

const serialized = JSON.stringify(registry, null, 2) + '\n';
if (process.argv.includes('--check')) {
  let existing = null;
  try {
    existing = await readFile(outputUrl, 'utf8');
  } catch (error) {
    if (error?.code !== 'ENOENT') throw error;
  }
  if (existing !== serialized) {
    process.stderr.write(
      existing == null
        ? 'Canonical registry is missing; run npm run registry:generate.\n'
        : 'Canonical registry is stale; run npm run registry:generate.\n',
    );
    process.exitCode = 1;
  } else {
    process.stdout.write(JSON.stringify({ entries: entries.length, output: outputUrl.pathname, current: true }) + '\n');
  }
} else {
  await writeFile(outputUrl, serialized, 'utf8');
  process.stdout.write(JSON.stringify({ entries: entries.length, output: outputUrl.pathname }) + '\n');
}
