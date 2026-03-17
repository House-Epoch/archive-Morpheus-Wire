/**
 * Test 3: Glyph Auto-Prompter — buildFramePrompt
 *
 * Tests glyph prompt assembly from scene data and entity fields.
 * Pure function tests — no DB or API mocks needed.
 */

import { describe, it, expect } from 'vitest';
import {
  buildFramePrompt,
  findKeyword,
  findAllKeywords,
  getShotType,
  getLighting,
  mapFactionUniformGlyphs,
  mapFactionEquipmentGlyphs,
  resolveCharacterFactionGlyphs,
  CLOTHING_GLYPH,
  HAIR_LENGTH_GLYPH,
  HAIR_COLOR_GLYPH,
  BUILD_GLYPH,
  SKIN_GLYPH,
  MOOD_GLYPH,
  ENV_GLYPH,
  TIME_GLYPH,
  ACTION_KEYWORDS,
  PROP_GLYPH,
  ERA_GLYPH,
  type EntityFields,
  type SceneFrame,
} from '../../src/context_engine/glyphs/auto-prompter.js';
import { MEDIA_PRESET } from '../../src/context_engine/glyphs/library.js';

// ─── Test fixtures ──────────────────────────────────────────────────────────

function makeScene(overrides: Partial<SceneFrame> = {}): SceneFrame {
  return {
    sceneNumber: 1,
    sceneHeading: 'INT. TAVERN - NIGHT',
    intExt: 'INT',
    location: 'TAVERN',
    timeOfDay: 'night',
    actionDescription: 'Lyra sits at the bar, looking at the door.',
    charactersPresent: ['Lyra'],
    dialogueLines: [{ character: 'Lyra', text: 'Who goes there?' }],
    moodKeywords: ['tense'],
    ...overrides,
  };
}

function makeLyraFields(overrides: Partial<EntityFields> = {}): EntityFields {
  return {
    hairLength: 'long',
    hairStyle: 'flowing',
    hairColor: 'black',
    build: 'slender',
    skin: 'pale',
    clothing: ['jacket', 'boots'],
    clothingStyle: 'gothic',
    props: ['long_blade'],
    era: 'medieval',
    rawDescription: 'A tall slender woman with long flowing black hair, wearing a leather jacket and boots',
    ...overrides,
  };
}

// ─── Tests ──────────────────────────────────────────────────────────────────

describe('03 — Auto-Prompter: buildFramePrompt', () => {

  it('output contains MEDIA_PRESET prefix', () => {
    const scene = makeScene();
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    expect(result.prompt).toContain(MEDIA_PRESET);
    expect(result.prompt.startsWith(MEDIA_PRESET)).toBe(true);
  });

  it('output contains ◉ scene:: scope operator', () => {
    const scene = makeScene();
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    expect(result.prompt).toContain('◉ scene::');
  });

  it('glyphs are joined with ∧ operator', () => {
    const scene = makeScene();
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    // The glyphs portion should use ∧ as separator
    const glyphSection = result.prompt.split('◉ scene:: ')[1];
    expect(glyphSection).toContain(' ∧ ');
  });

  it('prompt ends with ⇒ ◈Pi (paint instruction)', () => {
    const scene = makeScene();
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    expect(result.prompt).toContain('⇒ ◈Pi');
  });

  it('includes environment glyph for INT scenes', () => {
    const scene = makeScene({ intExt: 'INT' });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Ein');
  });

  it('resolves environment from location keyword for EXT', () => {
    const scene = makeScene({ intExt: 'EXT', location: 'FOREST CLEARING' });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Efr');
  });

  it('falls back to ◈Ect for EXT with no matching env keyword', () => {
    const scene = makeScene({ intExt: 'EXT', location: 'UNKNOWN PLACE' });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Ect');
  });

  it('includes time glyph', () => {
    const scene = makeScene({ timeOfDay: 'night' });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Tnt');
  });

  it('defaults to ◈Tmd for unknown time of day', () => {
    const scene = makeScene({ timeOfDay: 'unknown_time' });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Tmd');
  });

  it('includes mood glyph', () => {
    const scene = makeScene({ moodKeywords: ['tense'] });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈MOtn');
  });

  it('defaults to ◈MOdr for unknown mood', () => {
    const scene = makeScene({ moodKeywords: ['unknown_mood'] });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈MOdr');
  });

  it('includes character appearance glyphs (hair, build, skin)', () => {
    const scene = makeScene();
    const fields = makeLyraFields();
    const result = buildFramePrompt(scene, { Lyra: fields });

    // Hair length: long -> ◈HlLg
    expect(result.glyphsUsed).toContain(HAIR_LENGTH_GLYPH['long']);
    // Hair color: black -> ◈Cbk
    expect(result.glyphsUsed).toContain(HAIR_COLOR_GLYPH['black']);
    // Build: slender -> ◈BbSl
    expect(result.glyphsUsed).toContain(BUILD_GLYPH['slender']);
    // Skin: pale -> ◈BsPl
    expect(result.glyphsUsed).toContain(SKIN_GLYPH['pale']);
  });

  it('includes clothing glyphs from entity fields', () => {
    const scene = makeScene();
    const fields = makeLyraFields({ clothing: ['jacket', 'boots'] });
    const result = buildFramePrompt(scene, { Lyra: fields });

    expect(result.glyphsUsed).toContain(CLOTHING_GLYPH['jacket']);
    expect(result.glyphsUsed).toContain(CLOTHING_GLYPH['boots']);
  });

  it('includes prop glyphs from entity fields', () => {
    const scene = makeScene();
    const fields = makeLyraFields({ props: ['long_blade'] });
    const result = buildFramePrompt(scene, { Lyra: fields });

    expect(result.glyphsUsed).toContain(PROP_GLYPH['long_blade']);
  });

  it('includes era glyph from entity fields', () => {
    const scene = makeScene();
    const fields = makeLyraFields({ era: 'medieval' });
    const result = buildFramePrompt(scene, { Lyra: fields });

    expect(result.glyphsUsed).toContain(ERA_GLYPH['medieval']);
  });

  it('includes action glyphs from scene text', () => {
    const scene = makeScene({
      actionDescription: 'Lyra sits at the bar, looking at the door.',
    });
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    // "sits" should map to sitting glyph
    expect(result.glyphsUsed).toContain('◈Asn');
  });

  it('defaults to ◈Ast (standing) when no action keywords found', () => {
    const scene = makeScene({
      actionDescription: 'The room is empty.',
      charactersPresent: [],
      dialogueLines: [],
    });
    const result = buildFramePrompt(scene, {});

    expect(result.glyphsUsed).toContain('◈Ast');
  });

  it('includes lighting glyphs', () => {
    const scene = makeScene({ intExt: 'INT', timeOfDay: 'night', moodKeywords: ['tense'] });
    const result = buildFramePrompt(scene, {});

    // Night + INT should produce night_interior lighting
    const lightingGlyphs = result.glyphsUsed.filter(g => g.startsWith('◈L'));
    expect(lightingGlyphs.length).toBeGreaterThan(0);
  });

  it('handles two characters (top 2 limit)', () => {
    const scene = makeScene({
      charactersPresent: ['Lyra', 'Kael', 'Extra'],
    });
    const entityFields = {
      Lyra: makeLyraFields(),
      Kael: makeLyraFields({ hairColor: 'brown', build: 'athletic', clothing: ['armor'] }),
      Extra: makeLyraFields({ hairColor: 'red' }),
    };
    const result = buildFramePrompt(scene, entityFields);

    // Should include glyphs from Lyra and Kael but not Extra
    expect(result.glyphsUsed).toContain(HAIR_COLOR_GLYPH['black']); // Lyra
    expect(result.glyphsUsed).toContain(BUILD_GLYPH['athletic']); // Kael
    expect(result.characters).toEqual(['Lyra', 'Kael']);
  });

  it('gracefully handles missing entity fields', () => {
    const scene = makeScene({ charactersPresent: ['Unknown'] });
    const result = buildFramePrompt(scene, {});

    // Should still produce a valid prompt
    expect(result.prompt).toContain(MEDIA_PRESET);
    expect(result.glyphCount).toBeGreaterThan(0);
  });

  it('gracefully handles entity with all undefined fields', () => {
    const scene = makeScene();
    const emptyFields: EntityFields = {
      clothing: [],
      props: [],
    };
    const result = buildFramePrompt(scene, { Lyra: emptyFields });

    expect(result.prompt).toContain(MEDIA_PRESET);
    expect(result.glyphCount).toBeGreaterThan(0);
  });

  it('deduplicates glyphs while preserving order', () => {
    const scene = makeScene({
      actionDescription: 'sits and sits again',
    });
    const result = buildFramePrompt(scene, {});

    // ◈Asn should appear only once even though "sits" appears twice in text
    const sittingCount = result.glyphsUsed.filter(g => g === '◈Asn').length;
    expect(sittingCount).toBe(1);

    // glyphsUsed should have no duplicates
    const unique = new Set(result.glyphsUsed);
    expect(unique.size).toBe(result.glyphsUsed.length);
  });

  it('glyphCount matches glyphsUsed length', () => {
    const scene = makeScene();
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() });

    expect(result.glyphCount).toBe(result.glyphsUsed.length);
  });

  it('returns correct metadata (frameNumber, location, mood, characters)', () => {
    const scene = makeScene({
      location: 'TAVERN',
      moodKeywords: ['tense'],
      charactersPresent: ['Lyra'],
    });
    const result = buildFramePrompt(scene, { Lyra: makeLyraFields() }, 2);

    expect(result.frameNumber).toBe(3); // 0-indexed + 1
    expect(result.location).toBe('TAVERN');
    expect(result.mood).toBe('tense');
    expect(result.characters).toEqual(['Lyra']);
  });
});

describe('03 — Auto-Prompter: findKeyword', () => {
  it('finds first matching keyword (case-insensitive)', () => {
    expect(findKeyword('He is RUNNING fast', ACTION_KEYWORDS)).toBe('◈Arn');
  });

  it('returns null when no match', () => {
    expect(findKeyword('No action here', { flying: '◈Fly' })).toBeNull();
  });
});

describe('03 — Auto-Prompter: findAllKeywords', () => {
  it('finds multiple matches up to limit', () => {
    const text = 'standing and running and walking';
    const results = findAllKeywords(text, ACTION_KEYWORDS, 2);

    expect(results).toHaveLength(2);
    results.forEach(r => expect(r).toMatch(/^◈A/));
  });

  it('deduplicates glyph IDs', () => {
    // "stands" and "standing" both map to ◈Ast
    const text = 'He stands there, standing firm';
    const results = findAllKeywords(text, ACTION_KEYWORDS, 5);

    const unique = new Set(results);
    expect(unique.size).toBe(results.length);
  });

  it('returns empty array when no matches', () => {
    expect(findAllKeywords('nothing here', ACTION_KEYWORDS)).toEqual([]);
  });
});

describe('03 — Auto-Prompter: getShotType', () => {
  it('detects explicit shot type from text', () => {
    expect(getShotType('A close-up of her face', 0, false, 1)).toBe('◈KsCU');
  });

  it('returns wide shot for establishing frame with no characters', () => {
    expect(getShotType('The city stretches before us', 0, false, 0)).toBe('◈KsWS');
  });

  it('returns close-up for dialogue with 1-2 characters', () => {
    expect(getShotType('Normal scene', 1, true, 1)).toBe('◈KsCU');
  });

  it('returns medium shot for dialogue with >2 characters', () => {
    expect(getShotType('Group scene', 1, true, 3)).toBe('◈KsMS');
  });

  it('defaults to medium shot', () => {
    expect(getShotType('Some action', 1, false, 1)).toBe('◈KsMS');
  });
});

describe('03 — Auto-Prompter: getLighting', () => {
  it('returns night_interior for INT + night', () => {
    const lighting = getLighting('INT', 'night', 'dramatic');
    expect(lighting).toEqual(['◈LdS', '◈LqS', '◈LtW']);
  });

  it('returns day_exterior for EXT + day', () => {
    const lighting = getLighting('EXT', 'day', 'calm');
    expect(lighting).toEqual(['◈LdF', '◈LqS', '◈LtN']);
  });

  it('returns dramatic lighting for grim mood', () => {
    const lighting = getLighting('EXT', 'day', 'grim');
    expect(lighting).toEqual(['◈LdS', '◈LqH', '◈LtC']);
  });

  it('returns dawn preset', () => {
    const lighting = getLighting('EXT', 'dawn', 'calm');
    expect(lighting).toEqual(['◈LdS', '◈LqS', '◈LtW']);
  });
});

describe('03 — Auto-Prompter: faction helpers', () => {
  it('mapFactionUniformGlyphs extracts clothing from text', () => {
    const glyphs = mapFactionUniformGlyphs('leather boots with denim pants');
    expect(glyphs.length).toBeGreaterThan(0);
    // Should find leather material and/or denim fabric
  });

  it('mapFactionUniformGlyphs returns empty for empty string', () => {
    expect(mapFactionUniformGlyphs('')).toEqual([]);
  });

  it('mapFactionEquipmentGlyphs extracts props', () => {
    const glyphs = mapFactionEquipmentGlyphs('carries a lantern and a map');
    expect(glyphs).toContain(PROP_GLYPH['lantern']);
    expect(glyphs).toContain(PROP_GLYPH['map']);
  });

  it('resolveCharacterFactionGlyphs returns empty when no faction', () => {
    const [clothing, props] = resolveCharacterFactionGlyphs({}, null);
    expect(clothing).toEqual([]);
    expect(props).toEqual([]);
  });

  it('resolveCharacterFactionGlyphs skips uniform when character has clothing', () => {
    const charFields = { clothing: 'A very long detailed clothing description that overrides faction defaults' };
    const factionFields = { uniform: 'leather boots', equipment: 'lantern' };

    const [clothing, props] = resolveCharacterFactionGlyphs(charFields, factionFields);
    expect(clothing).toEqual([]); // overridden by character's clothing
    expect(props.length).toBeGreaterThan(0); // equipment still inherited
  });
});
