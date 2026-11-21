import type { ScopeNode, ScopePrompt } from './schema.js';

/**
 * Clean initial workspace state: a single empty root `/world` scope and an empty Scope Prompt queue.
 * No mock buildings, actors, or pre-populated prompts are loaded.
 */
export const DEFAULT_SCOPES: Record<string, ScopeNode> = {
  '/world': {
    id: '/world',
    tag: 'World',
    title: 'Root World Scope',
    parent: null,
    w: 100,
    d: 100,
    heightZ: 30,
    unit: '1m',
    baseBiome: 'TEMPERATE_GRASSLAND',
    status: 'EMPTY',
    regions: [],
    worldEdges: [],
    zones: [],
    brushRegions: [],
    routes: [],
    frames: [],
    stickers: [],
    prefabs: [],
    actors: [],
    lights: [],
    timelines: [],
  },
};

export const DEFAULT_SCOPE_PROMPTS: ScopePrompt[] = [];
