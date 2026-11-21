/**
 * Test 2: Image Generation Orchestrator
 *
 * Tests generateEntityPortrait, generateSceneFrame, generateProjectCover,
 * loadLegendDataUri caching, and loadImageAsDataUri conversion.
 *
 * All DB queries and Replicate calls are mocked.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// ─── Mock modules at the top level ─────────────────────────────────────────

// Mock the DB module
vi.mock('../../src/db/index.js', () => ({
  db: {
    select: vi.fn(),
    insert: vi.fn().mockReturnValue({
      values: vi.fn().mockResolvedValue(undefined),
    }),
    update: vi.fn().mockReturnValue({
      set: vi.fn().mockReturnValue({
        where: vi.fn().mockResolvedValue(undefined),
      }),
    }),
  },
}));

// Mock the schema (just need the table references for eq() matching)
vi.mock('../../src/db/schema.js', () => ({
  entities: { id: 'entities.id', entityType: 'entities.entityType', sourceId: 'entities.sourceId' },
  entityFields: { entityId: 'entityFields.entityId', fieldName: 'entityFields.fieldName', fieldValue: 'entityFields.fieldValue' },
  points: { id: 'points.id', title: 'points.title', ordinal: 'points.ordinal' },
  pointCharacters: { pointId: 'pointCharacters.pointId', entityId: 'pointCharacters.entityId', characterName: 'pointCharacters.characterName' },
  frameComponents: { framePointId: 'frameComponents.framePointId', componentType: 'frameComponents.componentType', ordinal: 'frameComponents.ordinal', content: 'frameComponents.content', speaker: 'frameComponents.speaker' },
  worldContext: { sourceId: 'worldContext.sourceId', era: 'worldContext.era', biome: 'worldContext.biome', mood: 'worldContext.mood', architectureStyle: 'worldContext.architectureStyle', lightingStyle: 'worldContext.lightingStyle', colorPalette: 'worldContext.colorPalette', climate: 'worldContext.climate' },
  projects: { id: 'projects.id', name: 'projects.name', description: 'projects.description' },
  sources: { id: 'sources.id', projectId: 'sources.projectId' },
  entityImages: { entityId: 'entityImages.entityId', imageUrl: 'entityImages.imageUrl', imageType: 'entityImages.imageType' },
}));

// Mock drizzle-orm eq
vi.mock('drizzle-orm', () => ({
  eq: vi.fn((col, val) => ({ col, val })),
}));

// Mock Replicate client
vi.mock('../../src/services/replicate.js', () => ({
  callNanoBanana2: vi.fn(),
}));

// Mock fs/promises for legend loading
vi.mock('node:fs/promises', () => ({
  readFile: vi.fn(),
}));

// Mock image-storage to avoid Supabase client initialization at module load time
vi.mock('../../src/services/image-storage.js', () => ({
  uploadEntityImage: vi.fn().mockResolvedValue('https://mock.supabase.co/entity.jpg'),
  uploadProjectCover: vi.fn().mockResolvedValue('https://mock.supabase.co/cover.jpg'),
  ensureBuckets: vi.fn().mockResolvedValue(undefined),
  uploadGeneratedImage: vi.fn().mockResolvedValue('https://mock.supabase.co/generated.jpg'),
  uploadLegend: vi.fn().mockResolvedValue('https://mock.supabase.co/legend.jpg'),
  getImageUrl: vi.fn().mockReturnValue('https://mock.supabase.co/image.jpg'),
  deleteImage: vi.fn().mockResolvedValue(undefined),
}));

// Mock the auto-prompter
vi.mock('../../src/context_engine/glyphs/auto-prompter.js', async () => {
  const actual = await vi.importActual('../../src/context_engine/glyphs/auto-prompter.js') as Record<string, unknown>;
  return {
    ...actual,
    // Keep the real buildFramePrompt
  };
});

import { db } from '../../src/db/index.js';
import { callNanoBanana2 } from '../../src/services/replicate.js';
import { readFile } from 'node:fs/promises';
import { MEDIA_PRESET } from '../../src/context_engine/glyphs/library.js';

const mockedCallNano = vi.mocked(callNanoBanana2);
const mockedReadFile = vi.mocked(readFile);
const mockedDb = vi.mocked(db);

// ─── Chainable query builder mock ──────────────────────────────────────────

function mockQuery(rows: unknown[]) {
  const chain = {
    from: vi.fn().mockReturnThis(),
    where: vi.fn().mockReturnThis(),
    limit: vi.fn().mockResolvedValue(rows),
    // For queries without .limit() (pointCharacters, frameComponents, entityFields)
    then: undefined as unknown,
  };
  // Make the chain thenable so `await db.select().from().where()` resolves
  chain.then = (resolve: (v: unknown) => void) => Promise.resolve(rows).then(resolve);
  (chain as Record<string, unknown>)[Symbol.toStringTag] = 'Promise';

  // select() can take an optional fields object
  mockedDb.select.mockReturnValue(chain as never);
  return chain;
}

// Sequence of queries — each call to db.select() returns the next result
function mockQuerySequence(resultSets: unknown[][]) {
  let callIndex = 0;
  mockedDb.select.mockImplementation((() => {
    const rows = resultSets[callIndex] ?? [];
    callIndex++;
    const chain = {
      from: vi.fn().mockReturnThis(),
      where: vi.fn().mockReturnThis(),
      limit: vi.fn().mockResolvedValue(rows),
      then: undefined as unknown,
    };
    chain.then = (resolve: (v: unknown) => void) => Promise.resolve(rows).then(resolve);
    return chain;
  }) as never);
}

// ─── Setup ──────────────────────────────────────────────────────────────────

beforeEach(() => {
  vi.clearAllMocks();
  // Default: legend file read returns a small PNG buffer
  mockedReadFile.mockResolvedValue(Buffer.from('fake-png-data'));
  // Default fetch mock: covers image download steps in generateEntityPortrait and generateProjectCover
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: true,
    arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)),
    headers: new Headers({ 'content-type': 'image/jpeg' }),
  }) as unknown as typeof fetch;
});

// ─── Tests ──────────────────────────────────────────────────────────────────

describe('02 — Image Generator: generateEntityPortrait', () => {
  it('generates a portrait with correct aspect ratio and legend input', async () => {
    // Import fresh to reset cached legend
    vi.resetModules();

    const imgGen = await import('../../src/services/image-generator.js');

    // Query 1: entity lookup
    // Query 2: entity fields
    mockQuerySequence([
      [{ id: 'ent-1', entityType: 'character', name: 'Lyra' }],
      [
        { fieldName: 'appearance', fieldValue: 'tall woman with dark hair' },
        { fieldName: 'clothing', fieldValue: 'black jacket, boots' },
        { fieldName: 'hair', fieldValue: 'long flowing dark hair' },
      ],
    ]);

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/portrait.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateEntityPortrait('ent-1', 'src-1');

    expect(result.imageUrl).toBe('https://mock.supabase.co/entity.jpg');
    expect(result.glyphCount).toBeGreaterThan(0);

    // Verify callNanoBanana2 was called with correct args
    expect(mockedCallNano).toHaveBeenCalledOnce();
    const [prompt, imageInput, aspectRatio] = mockedCallNano.mock.calls[0];

    // Character portrait should be 2:3 (tall portrait — 1:1 not used, see image-generator.ts)
    expect(aspectRatio).toBe('2:3');

    // Prompt should start with MEDIA_PRESET
    expect(prompt).toContain(MEDIA_PRESET);
    expect(prompt).toContain('portrait::');

    // image_input[0] should be the legend data URI
    expect(imageInput).toHaveLength(1);
    expect(imageInput[0]).toMatch(/^data:image\/png;base64,/);
  });

  it('throws when entity not found', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([[]]);

    await expect(imgGen.generateEntityPortrait('missing', 'src-1'))
      .rejects.toThrow('Entity not found');
  });

  it('throws when image generation fails', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      [{ id: 'ent-1', entityType: 'character', name: 'Test' }],
      [],
    ]);

    mockedCallNano.mockResolvedValue({
      success: false,
      outputUrl: null,
      error: 'GPU overloaded',
      rawResponse: {},
    });

    await expect(imgGen.generateEntityPortrait('ent-1', 'src-1'))
      .rejects.toThrow('Image generation failed');
  });

  it('uses 16:9 for non-character entities', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      [{ id: 'ent-loc', entityType: 'location', name: 'Castle' }],
      [{ fieldName: 'appearance', fieldValue: 'ancient stone fortress' }],
    ]);

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/location.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateEntityPortrait('ent-loc', 'src-1');

    const [, , aspectRatio] = mockedCallNano.mock.calls[0];
    expect(aspectRatio).toBe('16:9');
    expect(result.imageUrl).toBe('https://mock.supabase.co/entity.jpg');
  });

  it('handles entity with no fields (empty appearance)', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      [{ id: 'ent-empty', entityType: 'character', name: 'Ghost' }],
      [], // no entity fields
    ]);

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/empty.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateEntityPortrait('ent-empty', 'src-1');
    expect(result.imageUrl).toBeTruthy();
    expect(result.glyphCount).toBe(0);
  });
});

describe('02 — Image Generator: generateSceneFrame', () => {
  it('builds scene frame with legend + character refs (Method 2)', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      // Query 1: point data
      [{ id: 'pt-1', title: 'INT. TAVERN - NIGHT', ordinal: 3 }],
      // Query 2: point characters
      [
        { entityId: 'ent-1', characterName: 'Lyra' },
        { entityId: 'ent-2', characterName: 'Kael' },
      ],
      // Query 3: frame components
      [
        { componentType: 'action', ordinal: 1, content: 'Lyra sits at the bar', speaker: null },
        { componentType: 'dialogue', ordinal: 2, content: 'What brings you here?', speaker: 'Lyra' },
      ],
      // Query 4: entity fields for Lyra
      [
        { fieldName: 'hair_length', fieldValue: 'long' },
        { fieldName: 'hair_color', fieldValue: 'black' },
        { fieldName: 'build', fieldValue: 'slender' },
        { fieldName: 'clothing', fieldValue: 'jacket, boots' },
      ],
      // Query 5: entity fields for Kael
      [
        { fieldName: 'hair_length', fieldValue: 'short' },
        { fieldName: 'build', fieldValue: 'athletic' },
        { fieldName: 'clothing', fieldValue: 'armor' },
      ],
      // Query 6: entity fields for Lyra portrait check
      [{ fieldName: 'portraitUrl', fieldValue: 'https://example.com/lyra.jpg' }],
      // Query 7: entity fields for Kael portrait check
      [{ fieldName: 'portraitUrl', fieldValue: null }],
    ]);

    // Mock fetch for loading character reference image
    const origFetch = globalThis.fetch;
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)),
      headers: new Headers({ 'content-type': 'image/jpeg' }),
    }) as unknown as typeof fetch;

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/scene.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateSceneFrame('src-1', 'pt-1', 0);

    expect(result.imageUrl).toBe('https://replicate.delivery/scene.jpg');
    expect(result.glyphCount).toBeGreaterThan(0);

    // Verify 16:9 aspect ratio for scene frames
    const [, , aspectRatio] = mockedCallNano.mock.calls[0];
    expect(aspectRatio).toBe('16:9');

    // Verify image_input has legend as first element
    const [, imageInput] = mockedCallNano.mock.calls[0];
    expect(imageInput.length).toBeGreaterThanOrEqual(1);
    expect(imageInput[0]).toMatch(/^data:image\/png;base64,/);

    globalThis.fetch = origFetch;
  });

  it('throws when point not found', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([[]]);

    await expect(imgGen.generateSceneFrame('src-1', 'missing-pt', 0))
      .rejects.toThrow('Point not found');
  });
});

describe('02 — Image Generator: generateProjectCover', () => {
  it('builds cinematic establishing shot from world context', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      // Query 1: project
      [{ id: 'proj-1', name: 'Epic Story', description: 'A sweeping fantasy saga' }],
      // Query 2: first source
      [{ id: 'src-1' }],
      // Query 3: world context
      [{
        era: 'medieval',
        biome: 'forest',
        mood: 'epic',
        architectureStyle: 'gothic cathedral',
        lightingStyle: 'dramatic',
        colorPalette: 'deep blues and golds',
        climate: 'temperate',
      }],
      // Query 4: location entities
      [{ id: 'ent-loc-1' }],
      // Query 5: entity fields for location (no ref image)
      [],
    ]);

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/cover.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateProjectCover('proj-1');

    expect(result.imageUrl).toBe('https://mock.supabase.co/cover.jpg');

    const [prompt, imageInput, aspectRatio] = mockedCallNano.mock.calls[0];

    // Cover should be 16:9
    expect(aspectRatio).toBe('16:9');

    // Prompt should include MEDIA_PRESET and scene scope
    expect(prompt).toContain(MEDIA_PRESET);
    expect(prompt).toContain('◉ scene::');

    // Should include world context fields
    expect(prompt).toContain('medieval');
    expect(prompt).toContain('forest');
    expect(prompt).toContain('epic');

    // Should include establishing shot glyph
    expect(prompt).toContain('◈KsWS');

    // image_input should have legend
    expect(imageInput[0]).toMatch(/^data:image\/png;base64,/);
  });

  it('falls back to project description when no world context', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([
      [{ id: 'proj-2', name: 'Minimal', description: 'A tale of two cities' }],
      [], // no sources
    ]);

    mockedCallNano.mockResolvedValue({
      success: true,
      outputUrl: 'https://replicate.delivery/fallback.jpg',
      error: null,
      rawResponse: {},
    });

    const result = await imgGen.generateProjectCover('proj-2');

    const [prompt] = mockedCallNano.mock.calls[0];
    expect(prompt).toContain('A tale of two cities');
    expect(result.imageUrl).toBeTruthy();
  });

  it('throws when project not found', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockQuerySequence([[]]);

    await expect(imgGen.generateProjectCover('missing'))
      .rejects.toThrow('Project not found');
  });
});

describe('02 — Image Generator: loadImageAsDataUri', () => {
  it('converts fetched image to base64 data URI', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    const origFetch = globalThis.fetch;
    const fakeBuffer = Buffer.from('JPEG-FAKE-DATA');
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      arrayBuffer: () => Promise.resolve(fakeBuffer.buffer.slice(
        fakeBuffer.byteOffset,
        fakeBuffer.byteOffset + fakeBuffer.byteLength,
      )),
      headers: new Headers({ 'content-type': 'image/jpeg' }),
    }) as unknown as typeof fetch;

    const uri = await imgGen.loadImageAsDataUri('https://example.com/photo.jpg');

    expect(uri).toMatch(/^data:image\/jpeg;base64,/);
    // Verify base64 decodes back to original content
    const b64Part = uri.split(',')[1];
    const decoded = Buffer.from(b64Part, 'base64');
    expect(decoded.toString()).toBe('JPEG-FAKE-DATA');

    globalThis.fetch = origFetch;
  });

  it('throws on HTTP error', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    const origFetch = globalThis.fetch;
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
    }) as unknown as typeof fetch;

    await expect(imgGen.loadImageAsDataUri('https://example.com/missing.jpg'))
      .rejects.toThrow('Failed to download image: HTTP 404');

    globalThis.fetch = origFetch;
  });
});

describe('02 — Image Generator: loadLegendDataUri caching', () => {
  it('caches the legend after first load', async () => {
    vi.resetModules();
    const imgGen = await import('../../src/services/image-generator.js');

    mockedReadFile.mockResolvedValue(Buffer.from('legend-png'));

    const uri1 = await imgGen.loadLegendDataUri();
    const uri2 = await imgGen.loadLegendDataUri();

    expect(uri1).toBe(uri2);
    expect(uri1).toMatch(/^data:image\/png;base64,/);
    // readFile should only be called once due to caching
    expect(mockedReadFile).toHaveBeenCalledTimes(1);
  });
});
