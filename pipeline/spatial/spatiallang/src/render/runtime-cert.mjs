/**
 * Pure runtime certification helpers (MCG-CONF-TG-15).
 * Models instancing groups, context-loss restore, and disposal without WebGL.
 */

/**
 * Group primitives the way the renderer instances (geometry+material key).
 */
export function groupForInstancing(primitives = []) {
  const groups = new Map();
  for (const p of primitives) {
    if (p.visible === false) continue;
    const key = [
      p.shape,
      JSON.stringify(p.size ?? null),
      p.radius ?? '',
      p.height ?? '',
      p.color,
      p.opacity,
      p.wireframe,
    ].join('|');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(p);
  }
  return [...groups.entries()].map(([key, items]) => ({
    key,
    count: items.length,
    drawCall: 1,
    items,
  }));
}

export function drawCallCount(primitives) {
  return groupForInstancing(primitives).length;
}

/**
 * Context-loss state machine (mirrors renderer hooks).
 */
export function createContextLifecycle() {
  return {
    state: 'ready',
    degradationLevel: 0,
    disposed: false,
    events: [],
  };
}

export function onContextLost(life) {
  if (life.disposed) return life;
  life.state = 'lost';
  life.events.push('lost');
  return life;
}

export function onContextRestored(life, { degradationLevel = 0 } = {}) {
  if (life.disposed) return life;
  life.state = 'restored';
  life.degradationLevel = degradationLevel;
  life.events.push('restored');
  // After restore, scene must be reloaded — transition to ready when loadScene completes.
  life.state = 'ready';
  life.events.push('ready');
  return life;
}

export function disposeRuntime(life) {
  life.state = 'disposed';
  life.disposed = true;
  life.events.push('disposed');
  return life;
}

/**
 * Hidden-page pause: no GPU work while hidden.
 */
export function shouldRenderFrame({ hidden = false, contextLost = false, disposed = false } = {}) {
  if (disposed || contextLost || hidden) return false;
  return true;
}
