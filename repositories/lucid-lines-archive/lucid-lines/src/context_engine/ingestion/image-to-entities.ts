/**
 * Image-to-Entities — converts ImageAnalysis into EntityProfile objects
 *
 * Maps detected characters, locations, and props from vision model output
 * into the canonical EntityProfile shape used by the resolve pipeline.
 */

import type { EntityProfile, Mention } from '../types.js';
import type { ImageAnalysis, CharacterDetail } from './image-analyzer.js';

// ─── Confidence Scoring ──────────────────────────────────────────────────────

function characterConfidence(char: CharacterDetail): number {
  let score = 0.3; // base: we know something is there
  const app = char.appearance;
  if (app.hair) score += 0.1;
  if (app.clothing) score += 0.1;
  if (app.build) score += 0.1;
  if (app.expression) score += 0.1;
  if (app.pose) score += 0.05;
  if (char.description.length > 20) score += 0.1;
  if (char.position) score += 0.05;
  return Math.min(score, 1);
}

function locationConfidence(analysis: ImageAnalysis): number {
  let score = 0.3;
  const loc = analysis.location;
  if (loc.setting && loc.setting !== 'Unknown') score += 0.2;
  if (loc.architecture) score += 0.1;
  if (loc.environment) score += 0.1;
  if (loc.lighting) score += 0.1;
  if (loc.timeOfDay && loc.timeOfDay !== 'unknown') score += 0.1;
  return Math.min(score, 1);
}

// ─── Conversion ──────────────────────────────────────────────────────────────

/**
 * Convert an ImageAnalysis result into an array of EntityProfiles
 * compatible with the existing resolve pipeline.
 */
export function imageAnalysisToEntities(analysis: ImageAnalysis): EntityProfile[] {
  const entities: EntityProfile[] = [];
  const imageMention: Mention = { text: '[image analysis]', sceneNumber: 0, offset: 0 };

  // Characters
  analysis.characters.forEach((char, i) => {
    const name = extractCharacterName(char, i);
    const conf = characterConfidence(char);

    entities.push({
      name,
      entityType: 'character',
      mentions: [{ ...imageMention, text: char.description }],
      relations: {},
      sceneIds: [0],
      actorHint: buildActorHint(char),
      ageVariants: [],
      lowConfidence: conf < 0.5,
    });
  });

  // Location
  if (analysis.location.setting && analysis.location.setting !== 'Unknown') {
    const conf = locationConfidence(analysis);
    const loc = analysis.location;
    const desc = [loc.setting, loc.architecture, loc.environment, loc.lighting]
      .filter(Boolean)
      .join(' — ');

    entities.push({
      name: loc.setting,
      entityType: 'location',
      mentions: [{ ...imageMention, text: desc }],
      relations: {},
      sceneIds: [0],
      actorHint: '',
      ageVariants: [],
      lowConfidence: conf < 0.5,
    });
  }

  // Props
  analysis.props.forEach((prop) => {
    entities.push({
      name: prop,
      entityType: 'prop',
      mentions: [{ ...imageMention, text: prop }],
      relations: {},
      sceneIds: [0],
      actorHint: '',
      ageVariants: [],
      lowConfidence: true, // props from images are inherently less certain
    });
  });

  return entities;
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

// Common non-name words that start sentences
const NON_NAME_STARTERS = new Set([
  'a', 'an', 'the', 'this', 'that', 'one', 'some', 'no', 'his', 'her', 'its',
  'my', 'your', 'our', 'their', 'two', 'three', 'four', 'five',
]);

function extractCharacterName(char: CharacterDetail, index: number): string {
  // Look for a proper name pattern: capitalized multi-word name (e.g., "Elena Voss")
  // Must be at least 2 words to distinguish from articles/determiners
  const multiWordName = char.description.match(/^([A-Z][a-z]{2,}(?:\s[A-Z][a-z]{2,})+)/);
  if (multiWordName) return multiWordName[1];

  // Single capitalized word that isn't a common article/determiner
  const singleName = char.description.match(/^([A-Z][a-z]{2,})/);
  if (singleName && !NON_NAME_STARTERS.has(singleName[1].toLowerCase())) {
    return singleName[1];
  }

  // Fallback to a positional label
  return `Character ${index + 1}`;
}

function buildActorHint(char: CharacterDetail): string {
  const parts: string[] = [];
  const app = char.appearance;
  if (app.build) parts.push(app.build);
  if (app.hair) parts.push(app.hair);
  if (app.expression) parts.push(app.expression);
  return parts.join(', ');
}
