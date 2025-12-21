/**
 * Tests for API client - Additional modules
 */

import {
  worldBibleApi,
  narrativeApi,
  storyboardApi,
} from '@/lib/api';

// Mock fetch globally
const mockFetch = jest.fn();
global.fetch = mockFetch;

// Mock isDemoMode
jest.mock('@/lib/mock-data', () => ({
  ...jest.requireActual('@/lib/mock-data'),
  isDemoMode: jest.fn(() => false),
}));

describe('API Client - Additional Modules', () => {
  beforeEach(() => {
    mockFetch.mockClear();
  });

  describe('worldBibleApi', () => {
    describe('addCharacter', () => {
      it('should call fetch with POST method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        const character = { name: 'Test Character', role: 'protagonist' };
        await worldBibleApi.addCharacter('project-123', character);

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/world-bible/project-123/characters'),
          expect.objectContaining({
            method: 'POST',
            body: JSON.stringify(character),
          })
        );
      });
    });

    describe('updateCharacter', () => {
      it('should call fetch with PUT method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        const data = { name: 'Updated Name' };
        await worldBibleApi.updateCharacter('project-123', 'char-1', data);

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/world-bible/project-123/characters/char-1'),
          expect.objectContaining({
            method: 'PUT',
            body: JSON.stringify(data),
          })
        );
      });
    });

    describe('generateFromPitch', () => {
      it('should call fetch with pitch in body', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        await worldBibleApi.generateFromPitch('project-123', 'A story about...');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/world-bible/project-123/generate/pitch'),
          expect.objectContaining({
            method: 'POST',
            body: JSON.stringify({ pitch: 'A story about...' }),
          })
        );
      });
    });

    describe('generateFromScript', () => {
      it('should call fetch with script in body', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        await worldBibleApi.generateFromScript('project-123', 'INT. SCENE - DAY');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/world-bible/project-123/generate/script'),
          expect.objectContaining({
            method: 'POST',
            body: JSON.stringify({ script: 'INT. SCENE - DAY' }),
          })
        );
      });
    });
  });

  describe('narrativeApi', () => {
    describe('getArcs', () => {
      it('should call fetch with correct URL', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: [] }),
        });

        await narrativeApi.getArcs('project-123');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/narrative/project-123/arcs'),
          expect.any(Object)
        );
      });
    });

    describe('getPlotPoints', () => {
      it('should call fetch with scope query param', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: [] }),
        });

        await narrativeApi.getPlotPoints('project-123', 'episode');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/narrative/project-123/plot-points?scope=episode'),
          expect.any(Object)
        );
      });
    });

    describe('addPlotPoint', () => {
      it('should call fetch with POST method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        const plotPoint = { title: 'Test Point', tension: 5 };
        await narrativeApi.addPlotPoint('project-123', plotPoint);

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/narrative/project-123/plot-points'),
          expect.objectContaining({
            method: 'POST',
            body: JSON.stringify(plotPoint),
          })
        );
      });
    });

    describe('generateStructure', () => {
      it('should call fetch with POST method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        await narrativeApi.generateStructure('project-123');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/narrative/project-123/generate'),
          expect.objectContaining({
            method: 'POST',
          })
        );
      });
    });
  });
});

