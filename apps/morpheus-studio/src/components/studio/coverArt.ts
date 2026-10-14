// How a cover is routed and where it came from, in the creator's words. Mirrors pipeline/media/cover_art.py.
import type { StudioCover } from '../../types';

export const COVER_MODEL_NAMES: Record<string, string> = {
  text2image_soul_v2: 'Soul 2.0', z_image: 'Z Image', gpt_image_2_5: 'GPT Image 2.5 Flare', nano_banana_2_1: 'Nano Banana 2.1',
};

export const COVER_SOURCE_LABEL: Record<string, string> = {
  upload: 'Your image', chosen: 'Chosen from the project', prompted: 'From your prompt',
  director: "From the director's prompt", auto: 'Made from the story', legacy: 'Earlier cover',
};

export interface CoverRoute { route: 'base' | 'edit'; model: string; fallback: string; ingredients: string[]; styleReference: boolean }

/**
 * The route the next render takes: from the story's plates with the style reference last (an edit),
 * or from words alone (a first image). An edit never goes without the style reference.
 */
export function coverRoute(cover: Pick<StudioCover, 'available' | 'styleReference'> | null | undefined, useIngredients: boolean): CoverRoute {
  if (useIngredients && cover?.styleReference) {
    return { route: 'edit', model: 'gpt_image_2_5', fallback: 'nano_banana_2_1', ingredients: (cover.available ?? []).map((i) => i.name), styleReference: true };
  }
  return { route: 'base', model: 'text2image_soul_v2', fallback: 'z_image', ingredients: [], styleReference: false };
}

/** One line for the route: models, then what goes in. */
export function coverRouteLine(route: Pick<CoverRoute, 'route' | 'model' | 'fallback' | 'ingredients'>): string {
  const models = `${COVER_MODEL_NAMES[route.model] ?? route.model} (${COVER_MODEL_NAMES[route.fallback] ?? route.fallback} fallback)`;
  if (route.route === 'base') return `${models} · from the words alone`;
  const inputs = route.ingredients.length ? `${route.ingredients.join(', ')}, then the style reference last` : 'the style reference as its only input';
  return `${models} · ${inputs}`;
}

/** Where the current cover came from: "Made from the story · GPT Image 2.5 Flare". */
export function coverSourceLine(cover: StudioCover | null | undefined): string {
  if (!cover?.path || !cover.source) return '';
  const model = cover.model ? COVER_MODEL_NAMES[cover.model] ?? cover.model : '';
  return [COVER_SOURCE_LABEL[cover.source] ?? cover.source, model].filter(Boolean).join(' · ');
}
