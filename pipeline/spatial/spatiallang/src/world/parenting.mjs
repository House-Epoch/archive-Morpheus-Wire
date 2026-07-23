/**
 * Parent-transform composition for SpatialLang v3.8.
 *
 * The reference profile intentionally supports yaw-first transforms: it is the
 * only rotation needed by the current placement grammar and keeps composition
 * deterministic and inexpensive.  Coordinates stored on an entity remain
 * parent-local; world coordinates are derived by walking the dotted hierarchy.
 */

function radians(degrees) {
  return (Number(degrees) * Math.PI) / 180;
}

export function rotateYaw(local, yawDegrees = 0) {
  const angle = radians(yawDegrees);
  const sin = Math.sin(angle);
  const cos = Math.cos(angle);
  return [local[0] * cos + local[2] * sin, local[1], -local[0] * sin + local[2] * cos];
}

export function composeTransform(parent, localPosition = [0, 0, 0], localRotation = [0, 0, 0]) {
  const parentPosition = parent?.position ?? [0, 0, 0];
  const parentRotation = parent?.rotation ?? [0, 0, 0];
  const offset = rotateYaw(localPosition, parentRotation[0] ?? 0);
  return {
    position: [
      parentPosition[0] + offset[0],
      parentPosition[1] + offset[1],
      parentPosition[2] + offset[2],
    ],
    rotation: [
      (parentRotation[0] ?? 0) + (localRotation[0] ?? 0),
      (parentRotation[1] ?? 0) + (localRotation[1] ?? 0),
      (parentRotation[2] ?? 0) + (localRotation[2] ?? 0),
    ],
  };
}

/** Longest existing dotted ancestor; IDs remain stable when siblings change. */
export function findDottedParent(id, entities) {
  const parts = String(id).split('.');
  while (parts.length > 1) {
    parts.pop();
    const candidate = parts.join('.');
    if (entities.has(candidate)) return candidate;
  }
  return null;
}

export function childIds(parentId, entities) {
  return [...entities.values()]
    .filter((entity) => entity.parentId === parentId)
    .map((entity) => entity.id)
    .sort();
}

/**
 * Move a parent and every attached descendant by the same world-space delta.
 * `move` is supplied by the compiler so primitive/label presentation follows
 * the semantic entity without this module knowing renderer details.
 */
export function translateHierarchy(parentId, delta, entities, move) {
  const visit = (id) => {
    const entity = entities.get(id);
    if (!entity || entity.deleted) return;
    move(entity, [
      entity.position[0] + delta[0],
      entity.position[1] + delta[1],
      entity.position[2] + delta[2],
    ]);
    for (const childId of childIds(id, entities)) visit(childId);
  };
  visit(parentId);
}

/** Attach while preserving the child's current world-space offset. */
export function attachToParent(child, parent) {
  child.parentId = parent.id;
  child.localPosition = [
    child.position[0] - parent.position[0],
    child.position[1] - parent.position[1],
    child.position[2] - parent.position[2],
  ];
  child.inheritsTransform = true;
  return child;
}

