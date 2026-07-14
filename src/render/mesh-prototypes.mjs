/**
 * Pure, low-poly representative mesh recipes.
 *
 * Parts use entity-local meters: X/Z are centered on the semantic origin and Y
 * starts at the entity base.  `size` is always the full local envelope of the
 * part, including non-uniform spheres/cylinders.  Compiler integration should
 * prefix the stable part `id`, transform `localPosition`, and retain a shared
 * entityId for selection and labels.
 */

export const MESH_PROTOTYPE_FORMAT = 'spatiallang-mesh-prototype';

/** Named actors face local +Z before their entity yaw is applied. */
export const ACTOR_LOCAL_FORWARD_AXIS = Object.freeze([0, 0, 1]);

const EPSILON = 1e-7;

function frozenProfile(id, code, kind, category, size, family, variant = 'default') {
  return Object.freeze({ id, code, kind, category, size: Object.freeze([...size]), family, variant });
}

const PROFILE_ROWS = [
  // Interior A
  ['mesh.furniture.chair', 'ch', 'static_mesh', 'interior', [0.6, 0.9, 0.6], 'seating', 'chair'],
  ['mesh.furniture.table', 'tb', 'static_mesh', 'interior', [1.6, 0.75, 0.9], 'surface', 'table'],
  ['mesh.furniture.desk', 'dk', 'static_mesh', 'interior', [1.4, 0.75, 0.7], 'surface', 'desk'],
  ['mesh.furniture.bed', 'bd', 'static_mesh', 'interior', [2, 0.55, 1.5], 'bed', 'bed'],
  ['mesh.furniture.end_table', 'et', 'static_mesh', 'interior', [0.55, 0.55, 0.55], 'surface', 'end-table'],
  ['mesh.storage.shelf', 'sh', 'static_mesh', 'interior', [1.2, 1.8, 0.4], 'shelf', 'shelf'],
  ['mesh.storage.cabinet', 'cb', 'static_mesh', 'interior', [1.2, 1, 0.5], 'case', 'cabinet'],
  ['mesh.furniture.counter', 'cn', 'static_mesh', 'interior', [1.8, 0.95, 0.7], 'surface', 'counter'],
  ['mesh.fixture.sink', 'sk', 'static_mesh', 'interior', [0.7, 0.9, 0.55], 'basin', 'pedestal'],
  ['mesh.fixture.kitchen_sink', 'ks', 'static_mesh', 'interior', [1.2, 0.9, 0.65], 'basin', 'counter'],
  ['mesh.fixture.toilet', 'tl', 'static_mesh', 'interior', [0.7, 0.8, 0.7], 'toilet', 'toilet'],
  ['mesh.appliance.refrigerator', 'fr', 'static_mesh', 'interior', [0.9, 1.9, 0.85], 'case', 'refrigerator'],
  // Architecture / exterior A
  ['mesh.architecture.door', 'dr', 'static_mesh', 'architecture', [1, 2.1, 0.15], 'framed-panel', 'door'],
  ['mesh.architecture.window', 'wd', 'static_mesh', 'architecture', [1.2, 1.1, 0.1], 'framed-panel', 'window'],
  ['module.building.stair', 'sr', 'module', 'architecture', [1.2, 1, 2.5], 'steps', 'stair'],
  ['module.building.hallway', 'hw', 'module', 'architecture', [2, 0.12, 5], 'slab', 'hallway'],
  ['module.building.room', 'rm', 'module', 'architecture', [4, 0.12, 4], 'slab', 'room'],
  ['prefab.architecture.stage', 'sg', 'prefab', 'architecture', [6, 0.6, 4], 'stage', 'stage'],
  ['prefab.building.house', 'hs', 'prefab', 'exterior', [10, 5, 8], 'building', 'house'],
  ['prefab.building.skyscraper', 'sy', 'prefab', 'exterior', [10, 28, 10], 'building', 'tower'],
  ['module.building.balcony', 'bl', 'module', 'architecture', [3, 0.2, 1.5], 'platform', 'balcony'],
  ['module.building.fire_escape', 'fe', 'module', 'architecture', [1.2, 3, 0.8], 'fire-escape', 'fire-escape'],
  ['module.site.yard', 'ya', 'module', 'exterior', [8, 0.05, 8], 'slab', 'yard'],
  ['mesh.architecture.fence', 'fn', 'static_mesh', 'exterior', [2, 1.2, 0.08], 'fence-panel', 'fence'],
  ['mesh.architecture.railing', 'rl', 'static_mesh', 'architecture', [2, 1, 0.08], 'fence-panel', 'railing'],
  ['mesh.fixture.lamp_post', 'lp', 'static_mesh', 'light', [0.25, 4.2, 0.25], 'lamp', 'post'],
  ['module.city.road', 'rd', 'module', 'exterior', [6, 0.08, 18], 'slab', 'road'],
  ['module.city.plaza', 'pz', 'module', 'exterior', [12, 0.08, 12], 'slab', 'plaza'],
  ['prefab.city.mall', 'ml', 'prefab', 'exterior', [24, 8, 16], 'building', 'mall'],
  ['prefab.city.gas_station', 'gs', 'prefab', 'exterior', [14, 5, 10], 'gas-station', 'gas-station'],
  ['prefab.building.shack', 'cab', 'prefab', 'exterior', [5, 3, 4], 'building', 'shack'],
  // Nature / actor / vehicle A
  ['mesh.vegetation.tree', 'tr', 'static_mesh', 'nature', [1.5, 5.5, 1.5], 'tree', 'tree'],
  ['mesh.vegetation.bush', 'bu', 'static_mesh', 'nature', [1.5, 1.2, 1.5], 'foliage', 'bush'],
  ['mesh.actor.mannequin_prop', 'mq', 'static_mesh', 'actor', [0.6, 1.9, 0.4], 'humanoid', 'mannequin'],
  ['mesh.vehicle.car', 'cr', 'static_mesh', 'vehicle', [4.2, 1.5, 1.8], 'road-vehicle', 'car'],
  ['mesh.vehicle.truck', 'tk', 'static_mesh', 'vehicle', [6.5, 2.5, 2.4], 'road-vehicle', 'truck'],
  ['mesh.vehicle.aircraft', 'pn', 'static_mesh', 'vehicle', [8, 2, 8], 'aircraft', 'aircraft'],
  // Architecture B
  ['mesh.architecture.wall_segment', 'wl', 'static_mesh', 'architecture', [3, 2.8, 0.15], 'wall', 'wall'],
  ['mesh.architecture.floor_slab', 'pad', 'static_mesh', 'architecture', [4, 0.12, 4], 'slab', 'floor'],
  ['mesh.architecture.ceiling', 'cov', 'static_mesh', 'architecture', [4, 0.12, 4], 'slab', 'ceiling'],
  ['mesh.architecture.roof', 'rf', 'static_mesh', 'architecture', [5, 0.3, 5], 'roof', 'roof'],
  ['mesh.architecture.gate', 'gt', 'static_mesh', 'architecture', [2.5, 2, 0.15], 'framed-panel', 'gate'],
  ['mesh.architecture.garage_door', 'gd', 'static_mesh', 'architecture', [3, 2.4, 0.15], 'framed-panel', 'garage-door'],
  ['mesh.architecture.column', 'cm', 'static_mesh', 'architecture', [0.45, 3, 0.45], 'column', 'column'],
  ['mesh.architecture.ramp', 'rp', 'static_mesh', 'architecture', [2, 0.4, 4], 'steps', 'ramp'],
  ['mesh.architecture.ladder', 'ld', 'static_mesh', 'architecture', [0.7, 3, 0.15], 'ladder', 'ladder'],
  ['module.building.elevator', 'el', 'module', 'architecture', [2, 2.5, 2], 'case', 'elevator'],
  ['mesh.architecture.bridge', 'bg', 'static_mesh', 'architecture', [8, 0.5, 3], 'bridge', 'bridge'],
  ['mesh.architecture.scaffold', 'scf', 'static_mesh', 'architecture', [3, 3, 1.2], 'scaffold', 'scaffold'],
  ['mesh.architecture.catwalk', 'cat', 'static_mesh', 'architecture', [4, 0.25, 1], 'platform', 'catwalk'],
  ['mesh.architecture.curtain', 'cur', 'static_mesh', 'architecture', [2, 2.4, 0.05], 'curtain', 'curtain'],
  // Interior B
  ['mesh.furniture.sofa', 'sf', 'static_mesh', 'interior', [2.1, 0.9, 0.9], 'seating', 'sofa'],
  ['mesh.furniture.armchair', 'ac', 'static_mesh', 'interior', [0.9, 0.95, 0.9], 'seating', 'armchair'],
  ['mesh.furniture.bench', 'bn', 'static_mesh', 'interior', [1.8, 0.8, 0.6], 'seating', 'bench'],
  ['mesh.furniture.barstool', 'bs', 'static_mesh', 'interior', [0.45, 1, 0.45], 'seating', 'stool'],
  ['mesh.furniture.booth', 'bo', 'static_mesh', 'interior', [1.8, 1.1, 1], 'seating', 'booth'],
  ['mesh.fixture.bathtub', 'bt', 'static_mesh', 'interior', [1.7, 0.65, 0.75], 'tub', 'bathtub'],
  ['mesh.furniture.coffee_table', 'ct', 'static_mesh', 'interior', [1.2, 0.45, 0.7], 'surface', 'coffee-table'],
  ['mesh.furniture.kitchen_island', 'is', 'static_mesh', 'interior', [2, 0.95, 0.9], 'surface', 'island'],
  ['mesh.furniture.bar_counter', 'ba', 'static_mesh', 'interior', [2.4, 1.05, 0.7], 'surface', 'bar-counter'],
  ['mesh.appliance.stove_oven', 'sv', 'static_mesh', 'interior', [0.8, 0.95, 0.7], 'case', 'stove'],
  ['mesh.appliance.microwave', 'mw', 'static_mesh', 'interior', [0.55, 0.35, 0.4], 'case', 'microwave'],
  ['mesh.appliance.dishwasher', 'dw', 'static_mesh', 'interior', [0.6, 0.85, 0.6], 'case', 'dishwasher'],
  ['mesh.appliance.washer', 'wm', 'static_mesh', 'interior', [0.65, 0.9, 0.65], 'case', 'washer'],
  ['mesh.appliance.dryer', 'dy', 'static_mesh', 'interior', [0.65, 0.9, 0.65], 'case', 'dryer'],
  ['mesh.storage.dresser', 'ds', 'static_mesh', 'interior', [1.4, 0.9, 0.55], 'case', 'dresser'],
  ['mesh.storage.wardrobe', 'wr', 'static_mesh', 'interior', [1.4, 2, 0.65], 'case', 'wardrobe'],
  ['mesh.fixture.mirror', 'mr', 'static_mesh', 'interior', [0.9, 1.4, 0.08], 'framed-panel', 'mirror'],
  ['mesh.fixture.shower', 'sw', 'static_mesh', 'interior', [1, 2.2, 1], 'shower', 'shower'],
  ['mesh.electronics.television', 'tv', 'static_mesh', 'interior', [1.3, 0.8, 0.12], 'framed-panel', 'television'],
  ['mesh.electronics.monitor', 'mn', 'static_mesh', 'interior', [0.65, 0.45, 0.12], 'framed-panel', 'monitor'],
  ['mesh.electronics.laptop', 'lt', 'static_mesh', 'interior', [0.35, 0.04, 0.25], 'laptop', 'laptop'],
  // Props
  ['prop.container.cup', 'cup', 'prop', 'prop', [0.1, 0.12, 0.1], 'vessel', 'cup'],
  ['prop.tableware.plate', 'plt', 'prop', 'prop', [0.25, 0.03, 0.25], 'vessel', 'plate'],
  ['prop.container.bottle', 'jug', 'prop', 'prop', [0.1, 0.28, 0.1], 'vessel', 'bottle'],
  ['prop.media.book', 'bk', 'prop', 'prop', [0.18, 0.04, 0.25], 'layered', 'book'],
  ['prop.electronics.phone', 'tel', 'prop', 'prop', [0.08, 0.02, 0.16], 'layered', 'phone'],
  ['prop.container.bag', 'bag', 'prop', 'prop', [0.45, 0.55, 0.2], 'bag', 'bag'],
  ['prop.container.crate', 'crt', 'prop', 'prop', [0.8, 0.8, 0.8], 'crate', 'crate'],
  ['prop.container.barrel', 'vat', 'prop', 'prop', [0.65, 1, 0.65], 'vessel', 'barrel'],
  ['prop.weapon.generic', 'gun', 'prop', 'prop', [0.1, 0.1, 0.8], 'tool', 'generic'],
  // Lights
  ['mesh.light.ceiling', 'cl', 'static_mesh', 'light', [0.45, 0.12, 0.45], 'ceiling-light', 'ceiling'],
  ['mesh.light.floor_lamp', 'fl', 'static_mesh', 'light', [0.4, 1.6, 0.4], 'lamp', 'floor'],
  ['mesh.light.sconce', 'sc', 'static_mesh', 'light', [0.25, 0.35, 0.15], 'sconce', 'sconce'],
  ['mesh.light.traffic', 'tf', 'static_mesh', 'light', [0.35, 3.2, 0.35], 'traffic-light', 'traffic'],
  ['mesh.light.neon_sign', 'ns', 'static_mesh', 'light', [1.8, 0.7, 0.12], 'framed-panel', 'neon'],
  // Urban / exterior
  ['mesh.urban.sidewalk', 'sid', 'static_mesh', 'exterior', [2, 0.12, 8], 'slab', 'sidewalk'],
  ['mesh.urban.crosswalk', 'zeb', 'static_mesh', 'exterior', [4, 0.03, 3], 'striped-slab', 'crosswalk'],
  ['mesh.urban.parking_lot', 'lot', 'static_mesh', 'exterior', [12, 0.05, 10], 'striped-slab', 'parking-lot'],
  ['mesh.urban.trash_can', 'tc', 'static_mesh', 'exterior', [0.5, 0.8, 0.5], 'vessel', 'bin'],
  ['mesh.urban.bus_stop', 'hub', 'static_mesh', 'exterior', [3, 2.5, 1.2], 'shelter', 'bus-stop'],
  ['mesh.urban.hydrant', 'hy', 'static_mesh', 'exterior', [0.35, 0.7, 0.35], 'hydrant', 'hydrant'],
  ['mesh.urban.sign', 'sn', 'static_mesh', 'exterior', [0.7, 2, 0.15], 'sign', 'sign'],
  ['mesh.urban.billboard', 'bb', 'static_mesh', 'exterior', [5, 3.5, 0.4], 'billboard', 'billboard'],
  ['mesh.urban.awning', 'aw', 'static_mesh', 'exterior', [2.5, 0.25, 1.2], 'awning', 'awning'],
  ['mesh.urban.dumpster', 'dm', 'static_mesh', 'exterior', [1.8, 1.2, 1], 'case', 'dumpster'],
  // Nature
  ['mesh.terrain.rock', 'rk', 'static_mesh', 'nature', [1.2, 0.9, 1], 'terrain-mass', 'rock'],
  ['mesh.terrain.hill', 'hl', 'static_mesh', 'nature', [8, 3, 8], 'terrain-mass', 'hill'],
  ['mesh.terrain.water_plane', 'wt', 'static_mesh', 'nature', [10, 0.03, 10], 'slab', 'water'],
  ['mesh.terrain.cliff', 'cf', 'static_mesh', 'nature', [6, 5, 2], 'cliff', 'cliff'],
  ['mesh.terrain.grass_patch', 'gp', 'static_mesh', 'nature', [2, 0.03, 2], 'grass', 'grass'],
  ['mesh.terrain.log', 'lg', 'static_mesh', 'nature', [0.5, 0.5, 2.4], 'log', 'log'],
  ['mesh.terrain.flowerbed', 'fbd', 'static_mesh', 'nature', [2, 0.2, 1], 'flowerbed', 'flowerbed'],
  // Vehicle B
  ['mesh.vehicle.bus', 'bus', 'static_mesh', 'vehicle', [10, 3.2, 2.5], 'road-vehicle', 'bus'],
  ['mesh.vehicle.van', 'vn', 'static_mesh', 'vehicle', [5, 2.2, 2], 'road-vehicle', 'van'],
  ['mesh.vehicle.motorcycle', 'mc', 'static_mesh', 'vehicle', [2.1, 1.2, 0.7], 'cycle', 'motorcycle'],
  ['mesh.vehicle.bicycle', 'bc', 'static_mesh', 'vehicle', [1.8, 1.2, 0.5], 'cycle', 'bicycle'],
  ['mesh.vehicle.boat', 'boa', 'static_mesh', 'vehicle', [5, 1.5, 2], 'boat', 'boat'],
  ['mesh.vehicle.helicopter', 'hc', 'static_mesh', 'vehicle', [8, 3, 8], 'helicopter', 'helicopter'],
  ['mesh.vehicle.train', 'tn', 'static_mesh', 'vehicle', [14, 3.5, 3], 'road-vehicle', 'train'],
];

export const MESH_PROTOTYPE_PROFILES = Object.freeze(Object.fromEntries(
  PROFILE_ROWS.map((row) => [row[0], frozenProfile(...row)]),
));

function part(id, shape, size, localPosition, options = {}) {
  return {
    id,
    shape,
    size: size.map((value) => Math.max(EPSILON, Number(value))),
    localPosition: localPosition.map(Number),
    rotation: [...(options.rotation ?? [0, 0, 0])],
    materialRole: options.materialRole ?? 'body',
    colorFactor: options.colorFactor ?? 1,
    opacity: options.opacity ?? 1,
    segments: options.segments ?? (shape === 'sphere' ? 12 : shape === 'cylinder' || shape === 'cone' ? 10 : undefined),
  };
}

const box = (id, size, position, options) => part(id, 'box', size, position, options);
const sphere = (id, size, position, options) => part(id, 'sphere', size, position, options);
const cylinder = (id, size, position, options) => part(id, 'cylinder', size, position, options);
const cone = (id, size, position, options) => part(id, 'cone', size, position, options);

function rotationMatrix([yawDeg = 0, pitchDeg = 0, rollDeg = 0]) {
  const rad = Math.PI / 180;
  const y = yawDeg * rad;
  const x = pitchDeg * rad;
  const z = -rollDeg * rad;
  const cy = Math.cos(y), sy = Math.sin(y), cx = Math.cos(x), sx = Math.sin(x), cz = Math.cos(z), sz = Math.sin(z);
  return [
    [cy * cz + sy * sx * sz, -cy * sz + sy * sx * cz, sy * cx],
    [cx * sz, cx * cz, -sx],
    [-sy * cz + cy * sx * sz, sy * sz + cy * sx * cz, cy * cx],
  ];
}

export function prototypePartBounds(value) {
  const matrix = rotationMatrix(value.rotation ?? [0, 0, 0]);
  const half = value.size.map((number) => number / 2);
  const extent = [0, 1, 2].map((row) =>
    Math.abs(matrix[row][0]) * half[0] + Math.abs(matrix[row][1]) * half[1] + Math.abs(matrix[row][2]) * half[2],
  );
  return {
    min: value.localPosition.map((number, axis) => number - extent[axis]),
    max: value.localPosition.map((number, axis) => number + extent[axis]),
  };
}

export function prototypeBounds(parts) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const value of parts) {
    const bounds = prototypePartBounds(value);
    for (let axis = 0; axis < 3; axis += 1) {
      min[axis] = Math.min(min[axis], bounds.min[axis]);
      max[axis] = Math.max(max[axis], bounds.max[axis]);
    }
  }
  return { min, max, size: max.map((number, axis) => number - min[axis]) };
}

function seating([w, h, d], variant) {
  const seatT = h * 0.13;
  const seatY = variant === 'stool' ? h - seatT / 2 : h * 0.43;
  const values = [
    box('seat', [w, seatT, d * 0.78], [0, seatY, d * 0.11], { materialRole: 'upholstery', colorFactor: 1.06 }),
    box('base', [w * 0.68, Math.max(EPSILON, seatY - seatT / 2), variant === 'stool' ? d : d * 0.56], [0, (seatY - seatT / 2) / 2, variant === 'stool' ? 0 : d * 0.08], { materialRole: 'frame', colorFactor: 0.76 }),
  ];
  if (variant !== 'stool') {
    values.push(box('back', [w, h - seatY, d * 0.16], [0, seatY + (h - seatY) / 2, -d * 0.42], { materialRole: 'upholstery' }));
  } else {
    values.push(box('stem', [w * 0.18, h - seatT, d * 0.18], [0, (h - seatT) / 2, 0], { materialRole: 'frame', colorFactor: 0.72 }));
  }
  if (variant === 'armchair' || variant === 'sofa' || variant === 'booth') {
    const armW = w * 0.1;
    for (const side of [-1, 1]) {
      values.push(box('arm-' + (side < 0 ? 'l' : 'r'), [armW, h * 0.55, d], [side * (w / 2 - armW / 2), h * 0.42, 0], { materialRole: 'upholstery', colorFactor: 0.94 }));
    }
  }
  return values;
}

function surface([w, h, d], variant) {
  const topT = Math.max(h * 0.1, EPSILON);
  const values = [box('top', [w, topT, d], [0, h - topT / 2, 0], { materialRole: 'surface', colorFactor: 1.08 })];
  if (['counter', 'island', 'bar-counter'].includes(variant)) {
    values.push(box('carcass', [w * 0.86, h - topT, d * 0.82], [0, (h - topT) / 2, -d * 0.04], { materialRole: 'case', colorFactor: 0.84 }));
    values.push(box('toe-kick', [w * 0.72, h * 0.08, d * 0.7], [0, h * 0.04, d * 0.02], { materialRole: 'trim', colorFactor: 0.62 }));
  } else {
    const supportW = w * 0.09;
    for (const side of [-1, 1]) {
      values.push(box('support-' + (side < 0 ? 'l' : 'r'), [supportW, h - topT, d * 0.72], [side * (w / 2 - supportW / 2), (h - topT) / 2, 0], { materialRole: 'frame', colorFactor: 0.76 }));
    }
  }
  return values;
}

function bed([w, h, d]) {
  return [
    box('frame', [w, h * 0.25, d], [0, h * 0.125, 0], { materialRole: 'frame', colorFactor: 0.7 }),
    box('mattress', [w * 0.94, h * 0.5, d * 0.92], [w * 0.02, h * 0.5, 0], { materialRole: 'textile', colorFactor: 1.12 }),
    box('headboard', [w * 0.1, h, d], [-w * 0.45, h / 2, 0], { materialRole: 'frame', colorFactor: 0.82 }),
  ];
}

function shelf([w, h, d]) {
  const sideW = w * 0.08;
  const values = [
    box('side-l', [sideW, h, d], [-w / 2 + sideW / 2, h / 2, 0], { materialRole: 'frame', colorFactor: 0.75 }),
    box('side-r', [sideW, h, d], [w / 2 - sideW / 2, h / 2, 0], { materialRole: 'frame', colorFactor: 0.75 }),
  ];
  [0.03, 0.5, 0.97].forEach((level, index) => values.push(
    box('shelf-' + (index + 1), [w - sideW * 2, h * 0.06, d], [0, h * level, 0], { materialRole: 'shelf', colorFactor: 0.94 }),
  ));
  return values;
}

function caseMesh([w, h, d], variant) {
  const frontDepth = d * 0.04;
  const frontZ = d / 2 - frontDepth / 2;
  const values = [
    box('body', [w, h * 0.94, d], [0, h * 0.47, 0], { materialRole: 'case', colorFactor: 0.88 }),
    box('cap', [w, h * 0.06, d], [0, h * 0.97, 0], { materialRole: 'trim', colorFactor: 1.04 }),
  ];
  if (variant === 'washer' || variant === 'dryer') {
    values.push(cylinder('door', [w * 0.55, frontDepth, w * 0.55], [0, h * 0.52, frontZ], { rotation: [0, 90, 0], materialRole: 'glass', colorFactor: 0.55 }));
  } else {
    values.push(box('front', [w * 0.82, h * 0.7, frontDepth], [0, h * 0.52, frontZ], { materialRole: 'door', colorFactor: 1.03 }));
  }
  values.push(box('handle', [w * 0.38, Math.max(h * 0.025, EPSILON), frontDepth], [w * 0.17, h * 0.72, frontZ], { materialRole: 'metal', colorFactor: 0.48 }));
  return values;
}

function basin([w, h, d], variant) {
  const pedestalW = variant === 'counter' ? w * 0.75 : w * 0.38;
  return [
    box('pedestal', [pedestalW, h * 0.72, d * 0.62], [0, h * 0.36, 0], { materialRole: 'base', colorFactor: 0.9 }),
    box('counter', [w, h * 0.12, d], [0, h * 0.78, 0], { materialRole: 'surface', colorFactor: 1.08 }),
    sphere('bowl', [w * 0.7, h * 0.2, d * 0.7], [0, h * 0.86, 0], { materialRole: 'basin', colorFactor: 0.96 }),
    box('backsplash', [w, h * 0.14, d * 0.08], [0, h * 0.93, -d * 0.46], { materialRole: 'trim', colorFactor: 1.02 }),
  ];
}

function toilet([w, h, d]) {
  return [
    box('base', [w, h * 0.24, d], [0, h * 0.12, 0], { materialRole: 'ceramic', colorFactor: 0.92 }),
    sphere('bowl', [w * 0.78, h * 0.34, d * 0.72], [0, h * 0.39, d * 0.08], { materialRole: 'ceramic', colorFactor: 1.06 }),
    box('tank', [w * 0.75, h * 0.52, d * 0.3], [0, h * 0.74, -d * 0.35], { materialRole: 'ceramic' }),
  ];
}

function framedPanel([w, h, d], variant) {
  // Door/window generators rotate their envelope by swapping X/Z dimensions,
  // so the frame must span whichever horizontal axis is longer.
  const spansX = w >= d;
  const span = spansX ? w : d;
  const depth = spansX ? d : w;
  const frameW = Math.min(span * 0.1, h * 0.08);
  const frameH = Math.min(h * 0.08, span * 0.12);
  const panelOpacity = variant === 'window' ? 0.3 : variant === 'mirror' ? 0.62 : variant === 'neon' ? 0.72 : 1;
  const panelRole = variant === 'window' ? 'glass' : variant === 'mirror' ? 'mirror' : variant === 'neon' ? 'emissive' : 'panel';
  const sideSize = spansX ? [frameW, h, depth] : [depth, h, frameW];
  const crossSize = spansX ? [span - frameW * 2, frameH, depth] : [depth, frameH, span - frameW * 2];
  const panelSize = spansX
    ? [span - frameW * 2, h - frameH * 2, depth * 0.4]
    : [depth * 0.4, h - frameH * 2, span - frameW * 2];
  const sideOffset = span / 2 - frameW / 2;
  return [
    box('frame-l', sideSize, spansX ? [-sideOffset, h / 2, 0] : [0, h / 2, -sideOffset], { materialRole: 'frame', colorFactor: 0.66 }),
    box('frame-r', sideSize, spansX ? [sideOffset, h / 2, 0] : [0, h / 2, sideOffset], { materialRole: 'frame', colorFactor: 0.66 }),
    box('frame-top', crossSize, [0, h - frameH / 2, 0], { materialRole: 'frame', colorFactor: 0.7 }),
    box('frame-bottom', crossSize, [0, frameH / 2, 0], { materialRole: 'frame', colorFactor: 0.7 }),
    box('panel', panelSize, [0, h / 2, 0], { materialRole: panelRole, opacity: panelOpacity, colorFactor: variant === 'neon' ? 1.35 : 1.02 }),
  ];
}

function steps([w, h, d]) {
  const count = 5;
  const runsX = w >= d;
  const run = runsX ? w : d;
  const width = runsX ? d : w;
  return Array.from({ length: count }, (_, index) => {
    const stepRun = run / count;
    const stepH = h * (index + 1) / count;
    return box(
      'step-' + (index + 1),
      runsX ? [stepRun, stepH, width] : [width, stepH, stepRun],
      runsX ? [-run / 2 + stepRun * (index + 0.5), stepH / 2, 0] : [0, stepH / 2, -run / 2 + stepRun * (index + 0.5)],
      { materialRole: 'tread', colorFactor: 0.82 + index * 0.03 },
    );
  });
}

function slab([w, h, d], variant) {
  const baseH = h * 0.62;
  const longX = w >= d;
  return [
    box('base', [w, baseH, d], [0, baseH / 2, 0], { materialRole: variant, colorFactor: 0.82 }),
    box('guide', longX ? [w, h - baseH, d * 0.06] : [w * 0.06, h - baseH, d], [0, baseH + (h - baseH) / 2, 0], { materialRole: 'marking', colorFactor: 1.25 }),
  ];
}

function stripedSlab([w, h, d], variant) {
  const values = slab([w, h, d], variant);
  const stripeCount = 4;
  for (let index = 0; index < stripeCount; index += 1) {
    values.push(box('stripe-' + (index + 1), [w * 0.1, h * 0.38, d * 0.82], [(-0.3 + index * 0.2) * w, h * 0.81, 0], { materialRole: 'marking', colorFactor: 1.35 }));
  }
  return values;
}

function stage([w, h, d]) {
  return [
    box('deck', [w, h * 0.28, d], [0, h * 0.86, 0], { materialRole: 'deck', colorFactor: 0.92 }),
    box('support-l', [w * 0.12, h * 0.72, d * 0.82], [-w * 0.4, h * 0.36, 0], { materialRole: 'support', colorFactor: 0.62 }),
    box('support-r', [w * 0.12, h * 0.72, d * 0.82], [w * 0.4, h * 0.36, 0], { materialRole: 'support', colorFactor: 0.62 }),
  ];
}

function building([w, h, d], variant) {
  if (variant === 'house' || variant === 'shack') {
    return [
      box('body', [w, h * 0.76, d], [0, h * 0.38, 0], { materialRole: 'facade', colorFactor: 0.88 }),
      cone('roof', [w, h * 0.24, d], [0, h * 0.88, 0], { materialRole: 'roof', colorFactor: 0.58, segments: 4 }),
      box('door', [w * 0.14, h * 0.42, d * 0.025], [0, h * 0.21, d / 2 - d * 0.0125], { materialRole: 'door', colorFactor: 0.54 }),
    ];
  }
  return [
    box('mass', [w, h * 0.94, d], [0, h * 0.47, 0], { materialRole: 'facade', colorFactor: 0.84 }),
    box('roof', [w, h * 0.06, d], [0, h * 0.97, 0], { materialRole: 'roof', colorFactor: 0.58 }),
    box('facade-band', [w, h * 0.04, d * 0.025], [0, h * 0.62, d / 2 - d * 0.0125], { materialRole: 'glass', opacity: 0.55, colorFactor: 1.15 }),
  ];
}

function platform([w, h, d]) {
  return [
    box('deck', [w, h * 0.64, d], [0, h * 0.32, 0], { materialRole: 'deck', colorFactor: 0.82 }),
    box('edge', [w, h * 0.36, d * 0.12], [0, h * 0.82, -d * 0.44], { materialRole: 'edge', colorFactor: 0.62 }),
  ];
}

function fireEscape([w, h, d]) {
  return [
    box('platform-low', [w, h * 0.05, d], [0, h * 0.25, 0], { materialRole: 'metal', colorFactor: 0.58 }),
    box('platform-high', [w, h * 0.05, d], [0, h * 0.95, 0], { materialRole: 'metal', colorFactor: 0.58 }),
    box('rail-l', [w * 0.07, h, d * 0.08], [-w * 0.465, h / 2, -d * 0.46], { materialRole: 'metal', colorFactor: 0.62 }),
    box('rail-r', [w * 0.07, h, d * 0.08], [w * 0.465, h / 2, -d * 0.46], { materialRole: 'metal', colorFactor: 0.62 }),
    box('ladder', [w * 0.65, h * 0.06, d * 0.08], [0, h * 0.58, -d * 0.46], { rotation: [0, 0, 62], materialRole: 'metal', colorFactor: 0.7 }),
  ];
}

function fencePanel([w, h, d]) {
  const postW = Math.min(w * 0.08, Math.max(d, w * 0.04));
  return [
    box('post-l', [postW, h, d], [-w / 2 + postW / 2, h / 2, 0], { materialRole: 'post', colorFactor: 0.72 }),
    box('post-r', [postW, h, d], [w / 2 - postW / 2, h / 2, 0], { materialRole: 'post', colorFactor: 0.72 }),
    box('rail-low', [w, h * 0.08, d], [0, h * 0.35, 0], { materialRole: 'rail', colorFactor: 0.9 }),
    box('rail-high', [w, h * 0.08, d], [0, h * 0.75, 0], { materialRole: 'rail', colorFactor: 0.9 }),
  ];
}

function lamp([w, h, d], variant) {
  const shadeH = h * (variant === 'post' ? 0.12 : 0.22);
  return [
    cylinder('base', [w, h * 0.06, d], [0, h * 0.03, 0], { materialRole: 'base', colorFactor: 0.55 }),
    cylinder('stem', [w * 0.22, h - shadeH - h * 0.06, d * 0.22], [0, h * 0.06 + (h - shadeH - h * 0.06) / 2, 0], { materialRole: 'metal', colorFactor: 0.66 }),
    cone('shade', [w, shadeH, d], [0, h - shadeH / 2, 0], { materialRole: 'emissive', colorFactor: 1.28 }),
  ];
}

function gasStation([w, h, d]) {
  return [
    box('shop', [w * 0.42, h * 0.72, d * 0.62], [-w * 0.27, h * 0.36, -d * 0.15], { materialRole: 'facade', colorFactor: 0.86 }),
    box('canopy', [w, h * 0.12, d], [0, h * 0.94, 0], { materialRole: 'canopy', colorFactor: 1.08 }),
    box('column-l', [w * 0.04, h * 0.88, d * 0.05], [w * 0.3, h * 0.44, -d * 0.35], { materialRole: 'column', colorFactor: 0.7 }),
    box('column-r', [w * 0.04, h * 0.88, d * 0.05], [w * 0.3, h * 0.44, d * 0.35], { materialRole: 'column', colorFactor: 0.7 }),
  ];
}

function tree([w, h, d]) {
  return [
    cylinder('trunk', [w * 0.18, h * 0.5, d * 0.18], [0, h * 0.25, 0], { materialRole: 'bark', colorFactor: 0.58 }),
    sphere('crown', [w, h * 0.68, d], [0, h * 0.66, 0], { materialRole: 'foliage', colorFactor: 1.04 }),
  ];
}

function foliage([w, h, d]) {
  return [
    sphere('mass', [w, h, d], [0, h / 2, 0], { materialRole: 'foliage' }),
    sphere('cluster', [w * 0.55, h * 0.62, d * 0.55], [w * 0.14, h * 0.57, -d * 0.1], { materialRole: 'foliage', colorFactor: 1.12 }),
  ];
}

function humanoid([w, h, d]) {
  const head = Math.min(w * 0.46, h * 0.16);
  return [
    box('leg-l', [w * 0.24, h * 0.46, d * 0.55], [-w * 0.17, h * 0.23, 0], { materialRole: 'body', colorFactor: 0.76 }),
    box('leg-r', [w * 0.24, h * 0.46, d * 0.55], [w * 0.17, h * 0.23, 0], { materialRole: 'body', colorFactor: 0.76 }),
    box('torso', [w, h * 0.38, d], [0, h * 0.62, 0], { materialRole: 'body' }),
    sphere('head', [head, h * 0.16, head], [0, h * 0.92, 0], { materialRole: 'skin', colorFactor: 1.15 }),
  ];
}

/**
 * Higher-fidelity key-cast silhouette.  Feet and the face project toward local
 * +Z, while asymmetric eyes/nose keep facing readable from elevated cameras.
 * Extras intentionally retain the four-part `humanoid` recipe above.
 */
function namedCastHumanoid([w, h, d]) {
  const footH = h * 0.055;
  const footD = d * 0.72;
  const lowerLegH = h * 0.245;
  const upperLegH = h * 0.255;
  const upperArmH = h * 0.2;
  const forearmH = h * 0.2;
  const armW = w * 0.16;
  const forearmW = w * 0.14;
  const eye = Math.min(w * 0.055, h * 0.022, d * 0.09);
  const noseW = Math.min(w * 0.1, h * 0.035, d * 0.18);
  const noseLength = d * 0.32;
  const side = (suffix, x) => [
    box('foot-' + suffix, [w * 0.27, footH, footD], [x, footH / 2, (d - footD) / 2], { materialRole: 'shoe', colorFactor: 0.28 }),
    cylinder('lower-leg-' + suffix, [w * 0.22, lowerLegH, d * 0.3], [x, h * 0.17, 0], { materialRole: 'trouser', colorFactor: 0.62, segments: 10 }),
    cylinder('upper-leg-' + suffix, [w * 0.25, upperLegH, d * 0.34], [x, h * 0.415, 0], { materialRole: 'trouser', colorFactor: 0.68, segments: 10 }),
  ];
  const arm = (suffix, x) => [
    cylinder('upper-arm-' + suffix, [armW, upperArmH, d * 0.18], [x, h * 0.755, 0], { materialRole: 'sleeve', colorFactor: 0.94, segments: 10 }),
    cylinder('forearm-' + suffix, [forearmW, forearmH, d * 0.16], [x, h * 0.575, d * 0.015], { materialRole: 'skin', colorFactor: 1.14, segments: 10 }),
    sphere('hand-' + suffix, [w * 0.16, h * 0.07, d * 0.18], [x, h * 0.46, d * 0.025], { materialRole: 'skin', colorFactor: 1.16, segments: 10 }),
  ];
  const eyeZ = d * 0.345;
  return [
    ...side('l', -w * 0.17),
    ...side('r', w * 0.17),
    box('pelvis', [w * 0.72, h * 0.12, d], [0, h * 0.56, 0], { materialRole: 'trouser', colorFactor: 0.66 }),
    sphere('abdomen', [w * 0.62, h * 0.15, d * 0.58], [0, h * 0.675, 0], { materialRole: 'shirt', colorFactor: 0.88, segments: 12 }),
    sphere('chest', [w * 0.74, h * 0.22, d * 0.68], [0, h * 0.79, 0], { materialRole: 'shirt', colorFactor: 1.02, segments: 12 }),
    ...arm('l', -w / 2 + armW / 2),
    ...arm('r', w / 2 - armW / 2),
    cylinder('neck', [w * 0.18, h * 0.07, d * 0.22], [0, h * 0.875, 0], { materialRole: 'skin', colorFactor: 1.13, segments: 10 }),
    sphere('head', [w * 0.48, h * 0.18, d * 0.64], [0, h * 0.91, d * 0.01], { materialRole: 'skin', colorFactor: 1.17, segments: 16 }),
    sphere('eye-l', [eye, eye, eye], [-w * 0.095, h * 0.93, eyeZ], { materialRole: 'eye', colorFactor: 0.18, segments: 8 }),
    sphere('eye-r', [eye, eye, eye], [w * 0.095, h * 0.93, eyeZ], { materialRole: 'eye', colorFactor: 0.18, segments: 8 }),
    cone('nose', [noseW, noseLength, noseW], [0, h * 0.9, d / 2 - noseLength / 2], {
      rotation: [0, 90, 0],
      materialRole: 'skin',
      colorFactor: 1.2,
      segments: 8,
    }),
  ];
}

function wall([w, h, d]) {
  return [
    box('panel-l', [w * 0.49, h, d], [-w * 0.255, h / 2, 0], { materialRole: 'wall', colorFactor: 0.9 }),
    box('panel-r', [w * 0.49, h, d], [w * 0.255, h / 2, 0], { materialRole: 'wall', colorFactor: 0.96 }),
  ];
}

function roof([w, h, d]) {
  return [
    box('deck', [w, h * 0.35, d], [0, h * 0.175, 0], { materialRole: 'roof', colorFactor: 0.62 }),
    cone('cap', [w, h * 0.65, d], [0, h * 0.675, 0], { materialRole: 'roof', colorFactor: 0.72, segments: 4 }),
  ];
}

function column([w, h, d]) {
  return [
    box('base', [w, h * 0.08, d], [0, h * 0.04, 0], { materialRole: 'stone', colorFactor: 0.76 }),
    cylinder('shaft', [w * 0.66, h * 0.84, d * 0.66], [0, h * 0.5, 0], { materialRole: 'stone', colorFactor: 0.92 }),
    box('capital', [w, h * 0.08, d], [0, h * 0.96, 0], { materialRole: 'stone', colorFactor: 0.82 }),
  ];
}

function ladder([w, h, d]) {
  const railW = w * 0.12;
  const values = [
    box('rail-l', [railW, h, d], [-w / 2 + railW / 2, h / 2, 0], { materialRole: 'metal', colorFactor: 0.65 }),
    box('rail-r', [railW, h, d], [w / 2 - railW / 2, h / 2, 0], { materialRole: 'metal', colorFactor: 0.65 }),
  ];
  [0.2, 0.5, 0.8].forEach((level, index) => values.push(box('rung-' + (index + 1), [w, h * 0.035, d], [0, h * level, 0], { materialRole: 'metal', colorFactor: 0.78 })));
  return values;
}

function bridge([w, h, d]) {
  return [
    box('deck', [w, h * 0.45, d], [0, h * 0.225, 0], { materialRole: 'deck', colorFactor: 0.78 }),
    box('rail-a', [w, h * 0.55, d * 0.06], [0, h * 0.725, -d * 0.47], { materialRole: 'rail', colorFactor: 0.62 }),
    box('rail-b', [w, h * 0.55, d * 0.06], [0, h * 0.725, d * 0.47], { materialRole: 'rail', colorFactor: 0.62 }),
  ];
}

function scaffold([w, h, d]) {
  const postW = w * 0.05;
  const values = [];
  for (const x of [-1, 1]) for (const z of [-1, 1]) values.push(box('post-' + x + '-' + z, [postW, h, d * 0.06], [x * (w / 2 - postW / 2), h / 2, z * d * 0.47], { materialRole: 'metal', colorFactor: 0.62 }));
  values.push(box('platform-low', [w, h * 0.04, d], [0, h * 0.25, 0], { materialRole: 'deck', colorFactor: 0.82 }));
  values.push(box('platform-high', [w, h * 0.04, d], [0, h * 0.8, 0], { materialRole: 'deck', colorFactor: 0.82 }));
  return values;
}

function curtain([w, h, d]) {
  return [
    box('cloth-l', [w * 0.49, h * 0.94, d], [-w * 0.255, h * 0.47, 0], { materialRole: 'textile', opacity: 0.86 }),
    box('cloth-r', [w * 0.49, h * 0.94, d], [w * 0.255, h * 0.47, 0], { materialRole: 'textile', opacity: 0.86, colorFactor: 1.08 }),
    cylinder('rod', [d, w, d], [0, h - d / 2, 0], { rotation: [0, 0, 90], materialRole: 'metal', colorFactor: 0.55 }),
  ];
}

function tub([w, h, d]) {
  return [
    box('body', [w, h * 0.78, d], [0, h * 0.39, 0], { materialRole: 'ceramic', colorFactor: 0.94 }),
    box('rim', [w, h * 0.22, d], [0, h * 0.89, 0], { materialRole: 'ceramic', colorFactor: 1.08 }),
    box('well', [w * 0.8, h * 0.18, d * 0.72], [0, h * 0.83, 0], { materialRole: 'water', colorFactor: 0.68 }),
  ];
}

function shower([w, h, d]) {
  const post = w * 0.06;
  return [
    box('tray', [w, h * 0.06, d], [0, h * 0.03, 0], { materialRole: 'ceramic', colorFactor: 0.9 }),
    box('frame-l', [post, h, post], [-w / 2 + post / 2, h / 2, -d / 2 + post / 2], { materialRole: 'frame', colorFactor: 0.58 }),
    box('frame-r', [post, h, post], [w / 2 - post / 2, h / 2, -d / 2 + post / 2], { materialRole: 'frame', colorFactor: 0.58 }),
    box('glass', [w - post * 2, h * 0.9, d * 0.025], [0, h * 0.51, -d / 2 + post / 2], { materialRole: 'glass', opacity: 0.28, colorFactor: 1.2 }),
    box('back', [w, h, d * 0.025], [0, h / 2, d / 2 - d * 0.0125], { materialRole: 'tile', colorFactor: 0.82 }),
  ];
}

function laptop([w, h, d]) {
  const baseH = h * 0.35;
  return [
    box('base', [w, baseH, d], [0, baseH / 2, 0], { materialRole: 'case', colorFactor: 0.72 }),
    box('screen', [w, h - baseH, d * 0.08], [0, baseH + (h - baseH) / 2, -d * 0.46], { materialRole: 'screen', colorFactor: 0.5 }),
  ];
}

function vessel([w, h, d], variant) {
  if (variant === 'plate') {
    return [
      cylinder('plate', [w, h * 0.7, d], [0, h * 0.35, 0], { materialRole: 'ceramic', colorFactor: 1.02 }),
      cylinder('rim', [w * 0.82, h * 0.3, d * 0.82], [0, h * 0.85, 0], { materialRole: 'ceramic', colorFactor: 1.14 }),
    ];
  }
  if (variant === 'bottle') {
    return [
      cylinder('body', [w, h * 0.72, d], [0, h * 0.36, 0], { materialRole: 'container' }),
      cylinder('neck', [w * 0.42, h * 0.28, d * 0.42], [0, h * 0.86, 0], { materialRole: 'container', colorFactor: 1.06 }),
    ];
  }
  if (variant === 'barrel' || variant === 'bin') {
    return [
      cylinder('body', [w, h, d], [0, h / 2, 0], { materialRole: 'container', colorFactor: 0.82 }),
      cylinder('band-low', [w, h * 0.06, d], [0, h * 0.22, 0], { materialRole: 'band', colorFactor: 0.52 }),
      cylinder('band-high', [w, h * 0.06, d], [0, h * 0.78, 0], { materialRole: 'band', colorFactor: 0.52 }),
    ];
  }
  // Cup: body owns the left edge; handle owns the right edge.
  return [
    cylinder('body', [w * 0.75, h, d], [-w * 0.125, h / 2, 0], { materialRole: 'container' }),
    box('handle', [w * 0.25, h * 0.5, d * 0.25], [w * 0.375, h * 0.58, 0], { materialRole: 'handle', colorFactor: 0.92 }),
  ];
}

function layered([w, h, d], variant) {
  return [
    box('base', [w, h * 0.55, d], [0, h * 0.275, 0], { materialRole: 'case', colorFactor: 0.72 }),
    box('face', [w * 0.92, h * 0.45, d * 0.9], [0, h * 0.775, 0], { materialRole: variant === 'phone' ? 'screen' : 'pages', colorFactor: variant === 'phone' ? 0.45 : 1.2 }),
  ];
}

function bag([w, h, d]) {
  return [
    box('body', [w, h * 0.78, d], [0, h * 0.39, 0], { materialRole: 'textile', colorFactor: 0.88 }),
    box('handle-l', [w * 0.12, h * 0.35, d * 0.18], [-w * 0.32, h * 0.825, 0], { materialRole: 'handle', colorFactor: 0.66 }),
    box('handle-r', [w * 0.12, h * 0.35, d * 0.18], [w * 0.32, h * 0.825, 0], { materialRole: 'handle', colorFactor: 0.66 }),
  ];
}

function crate([w, h, d]) {
  return [
    box('body', [w, h, d], [0, h / 2, 0], { materialRole: 'wood', colorFactor: 0.76 }),
    box('slat-a', [w, h * 0.1, d * 0.06], [0, h * 0.25, d / 2 - d * 0.03], { materialRole: 'wood', colorFactor: 1.1 }),
    box('slat-b', [w, h * 0.1, d * 0.06], [0, h * 0.75, d / 2 - d * 0.03], { materialRole: 'wood', colorFactor: 1.1 }),
  ];
}

function tool([w, h, d]) {
  return [
    box('barrel', [w, h * 0.35, d], [0, h * 0.68, 0], { materialRole: 'metal', colorFactor: 0.55 }),
    box('grip', [w, h * 0.65, d * 0.2], [0, h * 0.325, d * 0.18], { materialRole: 'grip', colorFactor: 0.72 }),
    box('sight', [w * 0.45, h * 0.12, d * 0.2], [0, h * 0.94, -d * 0.3], { materialRole: 'metal', colorFactor: 0.62 }),
  ];
}

function ceilingLight([w, h, d]) {
  return [
    cylinder('mount', [w * 0.72, h * 0.35, d * 0.72], [0, h * 0.175, 0], { materialRole: 'mount', colorFactor: 0.56 }),
    sphere('globe', [w, h * 0.65, d], [0, h * 0.675, 0], { materialRole: 'emissive', colorFactor: 1.35 }),
  ];
}

function sconce([w, h, d]) {
  return [
    box('plate', [w, h, d * 0.28], [0, h / 2, -d * 0.36], { materialRole: 'mount', colorFactor: 0.6 }),
    sphere('globe', [w * 0.78, h * 0.62, d * 0.72], [0, h * 0.58, d * 0.14], { materialRole: 'emissive', colorFactor: 1.32 }),
  ];
}

function trafficLight([w, h, d]) {
  return [
    cylinder('base', [w, h * 0.05, d], [0, h * 0.025, 0], { materialRole: 'metal', colorFactor: 0.55 }),
    cylinder('pole', [w * 0.25, h * 0.67, d * 0.25], [0, h * 0.385, 0], { materialRole: 'metal', colorFactor: 0.62 }),
    box('housing', [w, h * 0.28, d], [0, h * 0.86, 0], { materialRole: 'housing', colorFactor: 0.45 }),
    sphere('signal', [w * 0.58, h * 0.08, d * 0.2], [0, h * 0.88, d * 0.4], { materialRole: 'emissive', colorFactor: 1.35 }),
  ];
}

function shelter([w, h, d]) {
  return [
    box('post-l', [w * 0.05, h, d * 0.05], [-w * 0.475, h / 2, -d * 0.45], { materialRole: 'frame', colorFactor: 0.62 }),
    box('post-r', [w * 0.05, h, d * 0.05], [w * 0.475, h / 2, -d * 0.45], { materialRole: 'frame', colorFactor: 0.62 }),
    box('roof', [w, h * 0.08, d], [0, h * 0.96, 0], { materialRole: 'roof', colorFactor: 0.78 }),
    box('back', [w * 0.9, h * 0.75, d * 0.04], [0, h * 0.52, -d * 0.48], { materialRole: 'glass', opacity: 0.3, colorFactor: 1.1 }),
    box('bench', [w * 0.65, h * 0.08, d * 0.55], [0, h * 0.32, d * 0.05], { materialRole: 'seat', colorFactor: 0.9 }),
  ];
}

function hydrant([w, h, d]) {
  return [
    cylinder('body', [w * 0.62, h, d * 0.62], [0, h / 2, 0], { materialRole: 'metal' }),
    cylinder('base', [w, h * 0.12, d], [0, h * 0.06, 0], { materialRole: 'metal', colorFactor: 0.72 }),
    cylinder('cap', [w, h * 0.15, d], [0, h * 0.86, 0], { materialRole: 'metal', colorFactor: 1.08 }),
  ];
}

function sign([w, h, d]) {
  return [
    box('post', [w * 0.12, h * 0.72, d * 0.55], [0, h * 0.36, 0], { materialRole: 'post', colorFactor: 0.58 }),
    box('panel', [w, h * 0.38, d], [0, h * 0.81, 0], { materialRole: 'sign', colorFactor: 1.05 }),
  ];
}

function billboard([w, h, d]) {
  return [
    box('post-l', [w * 0.06, h * 0.72, d * 0.35], [-w * 0.32, h * 0.36, 0], { materialRole: 'post', colorFactor: 0.58 }),
    box('post-r', [w * 0.06, h * 0.72, d * 0.35], [w * 0.32, h * 0.36, 0], { materialRole: 'post', colorFactor: 0.58 }),
    box('panel', [w, h * 0.5, d], [0, h * 0.75, 0], { materialRole: 'sign', colorFactor: 1.08 }),
  ];
}

function awning([w, h, d]) {
  return [
    box('canopy', [w, h, d], [0, h / 2, 0], { materialRole: 'fabric', colorFactor: 1.05 }),
    box('stripe-a', [w * 0.12, h * 0.05, d], [-w * 0.25, h * 0.9, 0], { materialRole: 'fabric', colorFactor: 1.24 }),
    box('stripe-b', [w * 0.12, h * 0.05, d], [w * 0.25, h * 0.9, 0], { materialRole: 'fabric', colorFactor: 1.24 }),
  ];
}

function terrainMass([w, h, d], variant) {
  return [
    sphere('mass', [w, h, d], [0, h / 2, 0], { materialRole: variant, colorFactor: 0.88 }),
    sphere('facet', [w * 0.55, h * 0.48, d * 0.5], [w * 0.13, h * 0.58, -d * 0.12], { materialRole: variant, colorFactor: 1.06 }),
  ];
}

function cliff([w, h, d]) {
  return [
    box('face', [w, h * 0.9, d], [0, h * 0.45, 0], { materialRole: 'rock', colorFactor: 0.78 }),
    box('ledge', [w, h * 0.1, d * 0.72], [0, h * 0.95, -d * 0.14], { materialRole: 'rock', colorFactor: 1.02 }),
  ];
}

function grass([w, h, d]) {
  return [
    box('ground', [w, h * 0.45, d], [0, h * 0.225, 0], { materialRole: 'ground', colorFactor: 0.72 }),
    cone('tuft', [w * 0.2, h * 0.55, d * 0.2], [0, h * 0.725, 0], { materialRole: 'foliage', colorFactor: 1.15, segments: 5 }),
  ];
}

function log([w, h, d]) {
  // Fill the full meter envelope exactly (including nonuniform [w,h,d]).
  // Axis-aligned parts avoid pitch/roll float drift at 90° that breaks
  // envelopeMatches on rotated cylinders.
  const alongZ = d >= w;
  return [
    box('trunk', [w, h, d], [0, h / 2, 0], { materialRole: 'bark', colorFactor: 0.74 }),
    sphere(
      'knot',
      alongZ ? [w * 0.35, h * 0.35, d * 0.12] : [w * 0.12, h * 0.35, d * 0.35],
      [0, h * 0.68, 0],
      { materialRole: 'bark', colorFactor: 0.92 },
    ),
  ];
}

function flowerbed([w, h, d]) {
  return [
    box('soil', [w, h * 0.4, d], [0, h * 0.2, 0], { materialRole: 'soil', colorFactor: 0.62 }),
    cone('flower-a', [w * 0.16, h * 0.6, d * 0.22], [-w * 0.25, h * 0.7, 0], { materialRole: 'flower', colorFactor: 1.3, segments: 6 }),
    cone('flower-b', [w * 0.16, h * 0.6, d * 0.22], [w * 0.25, h * 0.7, 0], { materialRole: 'flower', colorFactor: 1.15, segments: 6 }),
  ];
}

function roadVehicle([w, h, d], variant) {
  const lengthAlongX = w >= d;
  const length = lengthAlongX ? w : d;
  const width = lengthAlongX ? d : w;
  const radius = Math.min(h * 0.2, width * 0.2);
  const wheelWidth = width * 0.1;
  const bodyH = h * 0.44;
  const values = [
    box('body', [w, bodyH, d], [0, radius + bodyH * 0.42, 0], { materialRole: 'body', colorFactor: 0.88 }),
    box('cabin', lengthAlongX ? [length * 0.46, h * 0.5, width * 0.82] : [width * 0.82, h * 0.5, length * 0.46], [0, h * 0.75, variant === 'truck' ? (lengthAlongX ? 0 : length * 0.17) : 0], { materialRole: 'cabin', colorFactor: 1.04 }),
  ];
  const alongPositions = [-length * 0.3, length * 0.3];
  const crossPositions = [-width / 2 + wheelWidth / 2, width / 2 - wheelWidth / 2];
  for (let ai = 0; ai < 2; ai += 1) for (let ci = 0; ci < 2; ci += 1) {
    const local = lengthAlongX ? [alongPositions[ai], radius, crossPositions[ci]] : [crossPositions[ci], radius, alongPositions[ai]];
    values.push(cylinder('wheel-' + ai + '-' + ci, [radius * 2, wheelWidth, radius * 2], local, { rotation: lengthAlongX ? [0, 90, 0] : [0, 0, 90], materialRole: 'tire', colorFactor: 0.28 }));
  }
  return values;
}

function aircraft([w, h, d]) {
  return [
    box('wing', [w, h * 0.08, d * 0.28], [0, h * 0.42, 0], { materialRole: 'wing', colorFactor: 0.94 }),
    box('fuselage', [w * 0.16, h * 0.58, d], [0, h * 0.42, 0], { materialRole: 'body' }),
    box('tail', [w * 0.28, h * 0.5, d * 0.12], [0, h * 0.75, -d * 0.44], { materialRole: 'tail', colorFactor: 0.84 }),
    box('gear', [w * 0.3, h * 0.12, d * 0.08], [0, h * 0.06, d * 0.08], { materialRole: 'gear', colorFactor: 0.35 }),
  ];
}

function cycle([w, h, d], variant) {
  const lengthAlongX = w >= d;
  const length = lengthAlongX ? w : d;
  const width = lengthAlongX ? d : w;
  const radius = Math.min(h * 0.38, length * 0.24);
  const wheelWidth = width * 0.18;
  const positions = [-length / 2 + radius, length / 2 - radius];
  const values = positions.map((along, index) => cylinder('wheel-' + (index + 1), [radius * 2, wheelWidth, radius * 2], lengthAlongX ? [along, radius, 0] : [0, radius, along], { rotation: lengthAlongX ? [0, 90, 0] : [0, 0, 90], materialRole: 'tire', colorFactor: 0.28 }));
  values.push(box('frame', lengthAlongX ? [length * 0.62, h * 0.12, width * 0.2] : [width * 0.2, h * 0.12, length * 0.62], [0, h * 0.48, 0], { materialRole: 'frame', colorFactor: variant === 'motorcycle' ? 0.75 : 0.95 }));
  values.push(box('handlebar', lengthAlongX ? [width * 0.12, h * 0.1, width] : [width, h * 0.1, width * 0.12], lengthAlongX ? [length * 0.3, h * 0.95, 0] : [0, h * 0.95, length * 0.3], { materialRole: 'metal', colorFactor: 0.58 }));
  return values;
}

function boat([w, h, d]) {
  return [
    box('hull', [w, h * 0.58, d], [0, h * 0.29, 0], { materialRole: 'hull', colorFactor: 0.78 }),
    box('deck', [w * 0.82, h * 0.1, d * 0.84], [0, h * 0.63, 0], { materialRole: 'deck', colorFactor: 1.05 }),
    box('cabin', [w * 0.42, h * 0.37, d * 0.54], [w * 0.12, h * 0.815, 0], { materialRole: 'cabin', colorFactor: 1.12 }),
  ];
}

function helicopter([w, h, d]) {
  return [
    sphere('fuselage', [w * 0.42, h * 0.58, d * 0.38], [0, h * 0.46, d * 0.08], { materialRole: 'body', colorFactor: 0.9 }),
    box('rotor-x', [w, h * 0.04, d * 0.04], [0, h * 0.98, 0], { materialRole: 'rotor', colorFactor: 0.32 }),
    box('rotor-z', [w * 0.04, h * 0.04, d], [0, h * 0.98, 0], { materialRole: 'rotor', colorFactor: 0.32 }),
    box('skid-l', [w * 0.35, h * 0.05, d * 0.04], [-w * 0.12, h * 0.025, d * 0.16], { materialRole: 'skid', colorFactor: 0.4 }),
    box('skid-r', [w * 0.35, h * 0.05, d * 0.04], [w * 0.12, h * 0.025, d * 0.16], { materialRole: 'skid', colorFactor: 0.4 }),
  ];
}

const BUILDERS = Object.freeze({
  seating, surface, bed, shelf, case: caseMesh, basin, toilet, 'framed-panel': framedPanel,
  steps, slab, 'striped-slab': stripedSlab, stage, building, platform, 'fire-escape': fireEscape,
  'fence-panel': fencePanel, lamp, 'gas-station': gasStation, tree, foliage, humanoid, wall, roof,
  column, ladder, bridge, scaffold, curtain, tub, shower, laptop, vessel, layered, bag, crate, tool,
  'ceiling-light': ceilingLight, sconce, 'traffic-light': trafficLight, shelter, hydrant, sign, billboard,
  awning, 'terrain-mass': terrainMass, cliff, grass, log, flowerbed, 'road-vehicle': roadVehicle,
  aircraft, cycle, boat, helicopter,
});

function validateSize(size) {
  if (!Array.isArray(size) || size.length !== 3 || size.some((value) => !Number.isFinite(Number(value)) || Number(value) <= 0)) {
    throw new TypeError('Mesh prototype size must contain three positive meter values');
  }
  return size.map(Number);
}

function envelopeMatches(bounds, size) {
  const expectedMin = [-size[0] / 2, 0, -size[2] / 2];
  const expectedMax = [size[0] / 2, size[1], size[2] / 2];
  return expectedMin.every((value, axis) => Math.abs(bounds.min[axis] - value) <= EPSILON) &&
    expectedMax.every((value, axis) => Math.abs(bounds.max[axis] - value) <= EPSILON);
}

export function hasMeshPrototype(entryOrId) {
  const id = typeof entryOrId === 'string' ? entryOrId : entryOrId?.id;
  return Object.hasOwn(MESH_PROTOTYPE_PROFILES, id);
}

/** Procedural actor fallback for internal cast/extra semantics not in the registry. */
export function buildGroundedHumanoidPrototype(size = [0.6, 1.9, 0.4], options = {}) {
  const resolvedSize = validateSize(size);
  const fidelity = options.fidelity === 'key-cast' ? 'key-cast' : 'representative';
  const builder = fidelity === 'key-cast' ? namedCastHumanoid : humanoid;
  const parts = builder(resolvedSize).map((value, index) => ({ ...value, ordinal: index + 1 }));
  const bounds = prototypeBounds(parts);
  if (!envelopeMatches(bounds, resolvedSize)) {
    const error = new Error('Grounded humanoid does not preserve its meter envelope');
    error.code = 'MESH_PROTOTYPE_ENVELOPE';
    throw error;
  }
  return {
    format: MESH_PROTOTYPE_FORMAT,
    formatVersion: '0.1.0',
    semanticId: options.semanticId ?? 'actor.person',
    code: options.code ?? 'person',
    family: 'humanoid',
    variant: options.variant ?? 'person',
    fidelity,
    localForwardAxis: [...ACTOR_LOCAL_FORWARD_AXIS],
    size: resolvedSize,
    parts,
    bounds,
    fallback: false,
  };
}

export function buildMeshPrototype(entryOrId, options = {}) {
  const id = typeof entryOrId === 'string' ? entryOrId : entryOrId?.id;
  const profile = MESH_PROTOTYPE_PROFILES[id];
  if (!profile) {
    const error = new Error('No procedural mesh prototype for ' + String(id));
    error.code = 'MESH_PROTOTYPE_MISSING';
    throw error;
  }
  const size = validateSize(options.size ?? entryOrId?.preview?.size ?? profile.size);
  const builder = BUILDERS[profile.family];
  if (!builder) throw new Error('Missing mesh family constructor ' + profile.family);
  const parts = builder(size, profile.variant).map((value, index) => ({ ...value, ordinal: index + 1 }));
  const bounds = prototypeBounds(parts);
  if (!envelopeMatches(bounds, size)) {
    const error = new Error('Mesh prototype ' + id + ' does not preserve its meter envelope');
    error.code = 'MESH_PROTOTYPE_ENVELOPE';
    error.expectedSize = size;
    error.bounds = bounds;
    throw error;
  }
  return {
    format: MESH_PROTOTYPE_FORMAT,
    formatVersion: '0.1.0',
    semanticId: profile.id,
    code: profile.code,
    family: profile.family,
    variant: profile.variant,
    size,
    parts,
    bounds,
    fallback: false,
  };
}

export function auditMeshPrototypeCoverage(entries = []) {
  const eligible = entries.filter((entry) => entry?.kind !== 'primitive');
  const eligibleIds = eligible.map(({ id }) => id).sort();
  const coveredIds = eligibleIds.filter((id) => hasMeshPrototype(id));
  const missingIds = eligibleIds.filter((id) => !hasMeshPrototype(id));
  const registryIds = new Set(eligibleIds);
  const unexpectedIds = Object.keys(MESH_PROTOTYPE_PROFILES).filter((id) => !registryIds.has(id)).sort();
  const profileMismatches = [];
  const singleOpaqueBoxIds = [];
  for (const entry of eligible) {
    const profile = MESH_PROTOTYPE_PROFILES[entry.id];
    if (!profile) continue;
    if (profile.code !== entry.code || profile.kind !== entry.kind || profile.category !== entry.category ||
      profile.size.some((value, axis) => value !== entry.preview?.size?.[axis])) {
      profileMismatches.push(entry.id);
      continue;
    }
    const prototype = buildMeshPrototype(entry);
    if ((entry.kind === 'static_mesh' || entry.kind === 'prop') && prototype.parts.length === 1 &&
      prototype.parts[0].shape === 'box' && prototype.parts[0].opacity >= 1) {
      singleOpaqueBoxIds.push(entry.id);
    }
  }
  const families = Object.fromEntries(
    Object.values(MESH_PROTOTYPE_PROFILES).reduce((map, profile) => {
      map.set(profile.family, (map.get(profile.family) ?? 0) + 1);
      return map;
    }, new Map()),
  );
  return {
    eligibleIds,
    coveredIds,
    missingIds,
    unexpectedIds,
    profileMismatches: profileMismatches.sort(),
    singleOpaqueBoxIds: singleOpaqueBoxIds.sort(),
    families,
    passed: missingIds.length === 0 && unexpectedIds.length === 0 && profileMismatches.length === 0 && singleOpaqueBoxIds.length === 0,
  };
}

export const MESH_PROTOTYPE_COVERAGE = Object.freeze({
  profileCount: Object.keys(MESH_PROTOTYPE_PROFILES).length,
  semanticIds: Object.freeze(Object.keys(MESH_PROTOTYPE_PROFILES).sort()),
  familyCount: new Set(Object.values(MESH_PROTOTYPE_PROFILES).map(({ family }) => family)).size,
});

export function tintPrototypeColor(hex, factor = 1) {
  const match = /^#?([0-9a-f]{6})$/iu.exec(String(hex ?? ''));
  if (!match) return hex;
  const value = Number.parseInt(match[1], 16);
  const channels = [(value >> 16) & 255, (value >> 8) & 255, value & 255]
    .map((channel) => Math.max(0, Math.min(255, Math.round(channel * Number(factor || 1)))));
  return '#' + channels.map((channel) => channel.toString(16).padStart(2, '0')).join('');
}
