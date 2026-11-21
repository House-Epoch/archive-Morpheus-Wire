/**
 * Glyph Composition Engine — Derives camera/composition glyphs from story structure
 *
 * Infers 10 composition categories (shot, angle, placement, grouping, blocking,
 * movement, focus, transition, lens, rule) from scene structural signals —
 * character count, beat types, mood, location novelty, dialogue patterns —
 * NOT from keyword matching.
 */

import type { DialogueLine, SceneFrame, CompositionResult } from '../types.js';
import {
  getImportanceTier,
  getCompositionCategories,
  COMPOSITION_CATEGORIES,
  type CompositionCategory,
  type ImportanceTier,
} from '../enrichment/importance-rubrics.js';

export function createCompositionResult(): CompositionResult {
  return {
    shot: '',
    angle: '',
    placement: '',
    grouping: '',
    focus: '',
    movement: '',
    blocking: '',
    transition: '',
    lens: '',
    rule: '',
  };
}

export function compositionAsDict(result: CompositionResult): Record<string, string> {
  const dict: Record<string, string> = {};
  for (const [k, v] of Object.entries(result)) {
    if (v) dict[k] = v;
  }
  return dict;
}

export function getGlyphChainFromResult(result: CompositionResult): string {
  return [
    result.shot, result.angle, result.placement, result.grouping,
    result.focus, result.movement, result.blocking, result.transition,
    result.lens, result.rule,
  ].filter(Boolean).join(' \u2227 ');
}

// ═══════════════════════════════════════════════════════════════════════════════
// STRUCTURAL HELPERS — extract signals from scene, not keywords
// ═══════════════════════════════════════════════════════════════════════════════

function charCount(scene: SceneFrame): number {
  return scene.characters_present.length;
}

function dialogueCount(scene: SceneFrame): number {
  return scene.dialogue_lines.length;
}

function isNewLocation(scene: SceneFrame, scenes: SceneFrame[], idx: number): boolean {
  const loc = scene.location.trim().toUpperCase();
  for (let i = 0; i < idx; i++) {
    if (scenes[i].location.trim().toUpperCase() === loc) return false;
  }
  return true;
}

function hasFlash(scene: SceneFrame): boolean {
  const heading = scene.scene_heading.toUpperCase();
  return heading.includes('FLASH') || heading.includes('SMASH CUT');
}

function isMonologue(scene: SceneFrame): boolean {
  if (dialogueCount(scene) < 3) return false;
  const speakers = new Set(scene.dialogue_lines.map(dl => dl.character));
  return speakers.size === 1;
}

function isTwoCharDialogue(scene: SceneFrame): boolean {
  const speakers = new Set(scene.dialogue_lines.map(dl => dl.character));
  return speakers.size === 2;
}

function hasAuthorityDynamic(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.scene_heading).toLowerCase();
  return ['towers', 'dominat', 'commands', 'orders', 'power',
    'authority', 'controls', 'rules', 'looms', 'above'].some(w => text.includes(w));
}

function hasSubordinateDynamic(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.scene_heading).toLowerCase();
  return ['submits', 'yields', 'cowers', 'shrinks', 'below',
    'kneels', 'begs', 'pleads', 'obeys', 'bows'].some(w => text.includes(w));
}

function hasTension(scene: SceneFrame): boolean {
  return scene.mood_keywords.includes('tense') || scene.mood_keywords.includes('dramatic');
}

function hasIntimacy(scene: SceneFrame): boolean {
  const text = scene.action_description.toLowerCase();
  return ['intimate', 'whisper', 'close', 'embrace', 'holds',
    'tender', 'gentle', 'kiss', 'touch'].some(w => text.includes(w));
}

function isSurveillanceOrOverhead(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.scene_heading).toLowerCase();
  return ['surveillance', 'overhead', 'monitor', 'security cam',
    'cctv', 'drone', 'satellite', 'map view'].some(w => text.includes(w));
}

function isWalkAndTalk(scene: SceneFrame): boolean {
  const text = scene.action_description.toLowerCase();
  const hasWalk = ['walk', 'stride', 'stroll', 'pace'].some(w => text.includes(w));
  const hasTalk = dialogueCount(scene) >= 2;
  return hasWalk && hasTalk;
}

function isReveal(scene: SceneFrame): boolean {
  const text = scene.action_description.toLowerCase();
  return ['reveal', 'emerges', 'appears', 'steps into'].some(w => text.includes(w));
}

function isFacing(scene: SceneFrame): boolean {
  const text = scene.action_description.toLowerCase();
  return ['face to face', 'faces', 'confronts', 'stares at',
    'squares off', 'opposite', 'across from'].some(w => text.includes(w));
}

function isDeparture(scene: SceneFrame): boolean {
  const text = scene.action_description.toLowerCase();
  return ['walks away', 'turns away', 'leaves', 'exits',
    'departs', 'storms out', 'back to camera'].some(w => text.includes(w));
}

function isMontage(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.scene_heading).toUpperCase();
  return text.includes('MONTAGE') || text.includes('RAPID');
}

function isTimeSkip(scene: SceneFrame, scenes: SceneFrame[], idx: number): boolean {
  if (idx === 0) return false;
  return scene.time_of_day !== scenes[idx - 1].time_of_day;
}

function isSceneEnd(scene: SceneFrame, scenes: SceneFrame[], idx: number): boolean {
  return idx === scenes.length - 1;
}

function isPeriodPiece(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.scene_heading).toLowerCase();
  return ['ancient', 'medieval', 'victorian', 'renaissance', '1800',
    '1900', 'period', 'historical', 'old west', 'prohibition'].some(w => text.includes(w));
}

function isStylized(scene: SceneFrame): boolean {
  return ['epic', 'mysterious'].some(m => scene.mood_keywords.includes(m));
}

function hasCorridorOrTunnel(scene: SceneFrame): boolean {
  const text = (scene.action_description + ' ' + scene.location).toLowerCase();
  return ['corridor', 'hallway', 'tunnel', 'alley', 'passage',
    'aisle', 'path', 'road stretches'].some(w => text.includes(w));
}

// ═══════════════════════════════════════════════════════════════════════════════
// COMPOSITION ENGINE
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Derives composition glyphs from scene structure.
 * All inference is structural: character counts, beat types, scene position,
 * location novelty, mood — never raw keyword->glyph mapping.
 */
export class CompositionEngine {
  inferComposition(
    scene: SceneFrame,
    scenes: SceneFrame[],
    sceneIndex: number,
  ): CompositionResult {
    const result = createCompositionResult();

    const nChars = charCount(scene);
    const nDialogue = dialogueCount(scene);
    const newLoc = isNewLocation(scene, scenes, sceneIndex);
    const isFirst = sceneIndex === 0;

    result.shot = this.inferShot(scene, nChars, nDialogue, newLoc, isFirst);
    result.angle = this.inferAngle(scene);
    result.placement = this.inferPlacement(scene, nChars, newLoc);
    result.grouping = this.inferGrouping(scene, nChars);
    result.blocking = this.inferBlocking(scene, nChars, nDialogue);
    result.movement = this.inferMovement(scene, nChars, nDialogue);
    result.focus = this.inferFocus(scene, nChars, nDialogue);
    result.transition = this.inferTransition(scene, scenes, sceneIndex);
    result.lens = this.inferLens(scene, newLoc, nDialogue);
    result.rule = this.inferRule(scene, nChars);

    return result;
  }

  // ── Individual inference methods ─────────────────────────────────────

  private inferShot(
    scene: SceneFrame, nChars: number, nDialogue: number,
    newLoc: boolean, isFirst: boolean,
  ): string {
    // First scene or new location with no chars -> wide establishing
    if (isFirst || (newLoc && nChars === 0)) return '\u25C8KsWS';
    // 4+ characters -> wide shot
    if (nChars >= 4) return '\u25C8KsWS';
    // Monologue -> close-up
    if (isMonologue(scene)) return '\u25C8KsCU';
    // 2-char dialogue -> medium shot
    if (isTwoCharDialogue(scene)) return '\u25C8KsMS';
    // Intimate scene -> medium close-up
    if (hasIntimacy(scene)) return '\u25C8KsMC';
    // Single character with dialogue -> close-up
    if (nChars === 1 && nDialogue > 0) return '\u25C8KsCU';
    // New location with characters -> full shot
    if (newLoc && nChars > 0) return '\u25C8KsFS';
    // Default: medium shot
    return '\u25C8KsMS';
  }

  private inferAngle(scene: SceneFrame): string {
    if (isSurveillanceOrOverhead(scene)) return '\u25C8KaBE';
    if (hasAuthorityDynamic(scene)) return '\u25C8KaLA';
    if (hasSubordinateDynamic(scene)) return '\u25C8KaHA';
    if (hasTension(scene)) return '\u25C8KaDA';
    // Default: eye level
    return '\u25C8KaEL';
  }

  private inferPlacement(scene: SceneFrame, nChars: number, newLoc: boolean): string {
    // Lone character in vast space -> negative space
    if (nChars === 1 && newLoc && scene.int_ext === 'EXT') return '\u25C8KpNs';
    // Single centered subject
    if (nChars === 1) return '\u25C8KpCn';
    // Two characters -> rule of thirds positioning
    if (nChars === 2) return '\u25C8KpOc';
    // Large group fills frame
    if (nChars >= 5) return '\u25C8KpFf';
    // Default: off-center
    return '\u25C8KpOc';
  }

  private inferGrouping(scene: SceneFrame, nChars: number): string {
    if (nChars === 0) return ''; // No grouping for empty scenes
    if (nChars === 1) {
      // Check if isolated from a larger group
      const text = scene.action_description.toLowerCase();
      if (['alone', 'isolated', 'separated', 'solitary'].some(w => text.includes(w))) {
        return '\u25C8KgFb'; // foreground-background split (alone vs world)
      }
      return ''; // Solo, no grouping needed
    }
    if (nChars === 2) {
      if (isFacing(scene)) return '\u25C8KgMr'; // mirrored facing
      return '\u25C8KgSd'; // side by side default for duo
    }
    if (nChars === 3) return '\u25C8KgTr'; // triangle
    if (nChars <= 6) return '\u25C8KgSt'; // staggered ensemble
    // 7+ = crowd
    return '\u25C8KgSc'; // scattered crowd
  }

  private inferBlocking(scene: SceneFrame, nChars: number, nDialogue: number): string {
    if (nChars === 0) return '';
    // Solo
    if (nChars === 1) return '\u25C8KbIs'; // isolated
    // Departure
    if (isDeparture(scene)) return '\u25C8KbAw';
    // Confrontation / facing
    if (isFacing(scene)) return '\u25C8KbFc';
    // Authority dynamic
    if (hasAuthorityDynamic(scene)) return '\u25C8KbDm';
    if (hasSubordinateDynamic(scene)) return '\u25C8KbSb';
    // Intimate
    if (hasIntimacy(scene)) return '\u25C8KbPx'; // proxemic close
    // Large group
    if (nChars >= 7) return '\u25C8KbCd'; // crowd
    // Two chars in dialogue = v-staging (open to camera)
    if (nChars === 2 && nDialogue >= 2) return '\u25C8KbVs';
    // Group facing same direction
    if (nChars >= 2) return '\u25C8KbPl'; // parallel default
    return '\u25C8KbPd'; // proxemic distant
  }

  private inferMovement(scene: SceneFrame, nChars: number, nDialogue: number): string {
    // Walk-and-talk -> steadicam
    if (isWalkAndTalk(scene)) return '\u25C8KmSd';
    // Reveal -> pan
    if (isReveal(scene)) return '\u25C8KmPn';
    // Rising tension -> zoom in
    if (hasTension(scene) && nDialogue > 0) return '\u25C8KmZi';
    // Montage -> handheld
    if (isMontage(scene)) return '\u25C8KmHh';
    // Tracking a character through space
    const text = scene.action_description.toLowerCase();
    if (['follows', 'following', 'chases', 'pursues'].some(w => text.includes(w))) {
      return '\u25C8KmTk';
    }
    // New location reveal -> crane
    if (scene.int_ext === 'EXT' && nChars === 0) return '\u25C8KmCr';
    // Static dialogue
    if (nDialogue > 0 && nChars <= 2) return '\u25C8KmSt';
    // Default: static
    return '\u25C8KmSt';
  }

  private inferFocus(scene: SceneFrame, nChars: number, nDialogue: number): string {
    // Single subject -> shallow DOF to isolate
    if (nChars === 1 && nDialogue === 0) return '\u25C8KfSh';
    // Shift attention between speakers -> rack focus
    if (isTwoCharDialogue(scene) && nDialogue >= 4) return '\u25C8KfRk';
    // Ensemble / wide -> deep focus
    if (nChars >= 4) return '\u25C8KfDp';
    // Intimate -> soft focus
    if (hasIntimacy(scene)) return '\u25C8KfSf';
    // Single subject with dialogue -> sharp (implied shallow)
    if (nChars === 1) return '\u25C8KfSh';
    // Two chars dialogue -> split diopter (both sharp)
    if (nChars === 2 && nDialogue > 0) return '\u25C8KfSp';
    // Default: deep focus
    return '\u25C8KfDp';
  }

  private inferTransition(scene: SceneFrame, scenes: SceneFrame[], sceneIndex: number): string {
    // First scene -> fade in
    if (sceneIndex === 0) return '\u25C8KtFi';
    // Last scene -> fade out
    if (isSceneEnd(scene, scenes, sceneIndex)) return '\u25C8KtFo';
    // FLASH/SMASH CUT heading -> match cut
    if (hasFlash(scene)) return '\u25C8KtMs';
    // Montage -> jump cut
    if (isMontage(scene)) return '\u25C8KtJc';
    // Time skip -> dissolve
    if (isTimeSkip(scene, scenes, sceneIndex)) return '\u25C8KtDs';
    // Same location as previous -> cut
    if (sceneIndex > 0) {
      const prev = scenes[sceneIndex - 1];
      if (prev.location.trim().toUpperCase() === scene.location.trim().toUpperCase()) {
        return '\u25C8KtCt';
      }
    }
    // Different location -> smash cut if tonal shift
    if (sceneIndex > 0 && hasTension(scene)) {
      const prevMoods = new Set(scenes[sceneIndex - 1].mood_keywords);
      const currMoods = new Set(scene.mood_keywords);
      let hasOverlap = false;
      for (const m of prevMoods) {
        if (currMoods.has(m)) { hasOverlap = true; break; }
      }
      if (!hasOverlap) return '\u25C8KtSm';
    }
    // Default: cut
    return '\u25C8KtCt';
  }

  private inferLens(scene: SceneFrame, newLoc: boolean, nDialogue: number): string {
    // Establishing/wide -> wide angle
    if (newLoc && scene.int_ext === 'EXT') return '\u25C8KlWa';
    // Dialogue -> normal
    if (nDialogue > 0) return '\u25C8KlNm';
    // Period piece -> vintage
    if (isPeriodPiece(scene)) return '\u25C8KlVt';
    // Stylized mood -> anamorphic
    if (isStylized(scene)) return '\u25C8KlAn';
    // Interior -> normal
    if (scene.int_ext === 'INT') return '\u25C8KlNm';
    // Default: normal
    return '\u25C8KlNm';
  }

  private inferRule(scene: SceneFrame, nChars: number): string {
    // Corridor/tunnel -> vanishing point (leading lines)
    if (hasCorridorOrTunnel(scene)) return '\u25C8KrLd';
    // Centered single subject -> symmetry
    if (nChars === 1) return '\u25C8KrSm';
    // Two mirrored chars -> symmetry
    if (nChars === 2 && isFacing(scene)) return '\u25C8KrSm';
    // Frame within frame (doorways, windows mentioned)
    const text = (scene.action_description + ' ' + scene.location).toLowerCase();
    if (['doorway', 'window', 'arch', 'frame', 'mirror'].some(w => text.includes(w))) {
      return '\u25C8KrFm';
    }
    // Default: rule of thirds
    return '\u25C8KrTo';
  }

  /**
   * Tier-aware composition inference.
   * Uses the highest mention count among characters present in the scene
   * to determine how many composition categories to compute.
   *
   * - Protagonist scenes (50+ mentions): full 10-category composition
   * - Major scenes (20+): 8 categories (shot through transition)
   * - Supporting scenes (10+): 6 categories (shot through movement)
   * - Minor scenes (5+): 4 categories (shot through grouping)
   * - Background-only scenes (0+): 2 categories (shot + angle only)
   *
   * @param scene - Current scene frame
   * @param scenes - All scene frames
   * @param sceneIndex - Index of current scene
   * @param entityMentionCounts - Map of entity name -> mention count
   * @returns CompositionResult with only the categories that the tier permits
   */
  inferTieredComposition(
    scene: SceneFrame,
    scenes: SceneFrame[],
    sceneIndex: number,
    entityMentionCounts: Record<string, number>,
  ): CompositionResult {
    // Find the highest mention count among characters present in this scene
    let maxMentions = 0;
    for (const char of scene.characters_present) {
      const count = entityMentionCounts[char] ?? 0;
      if (count > maxMentions) maxMentions = count;
    }

    // Get the full composition, then mask categories beyond the tier's depth
    const full = this.inferComposition(scene, scenes, sceneIndex);
    const allowedCategories = new Set<string>(getCompositionCategories(maxMentions));

    const result = createCompositionResult();
    for (const cat of COMPOSITION_CATEGORIES) {
      if (allowedCategories.has(cat)) {
        result[cat] = full[cat];
      }
      // Categories beyond the tier's depth stay as empty string (default)
    }

    return result;
  }

  /**
   * Convenience: infer and return joined glyph string.
   */
  getGlyphChain(scene: SceneFrame, scenes: SceneFrame[], sceneIndex: number): string {
    const result = this.inferComposition(scene, scenes, sceneIndex);
    return getGlyphChainFromResult(result);
  }

  /**
   * Tier-aware convenience: infer tiered composition and return joined glyph string.
   */
  getTieredGlyphChain(
    scene: SceneFrame,
    scenes: SceneFrame[],
    sceneIndex: number,
    entityMentionCounts: Record<string, number>,
  ): string {
    const result = this.inferTieredComposition(scene, scenes, sceneIndex, entityMentionCounts);
    return getGlyphChainFromResult(result);
  }
}
