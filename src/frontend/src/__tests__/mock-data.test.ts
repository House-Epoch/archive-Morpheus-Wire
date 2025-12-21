/**
 * Tests for mock-data utilities
 */

import {
  isDemoMode,
  mockResponse,
  MOCK_WORLD_BIBLE,
  MOCK_CONTEXT_STATS,
  MOCK_CONTEXT_GRAPH,
} from '@/lib/mock-data';

describe('mock-data utilities', () => {
  describe('isDemoMode', () => {
    // Note: Testing window.location in jsdom is tricky
    // We'll test the function logic by checking the current behavior
    it('should return false when not on demo path (default)', () => {
      // By default, jsdom sets pathname to '/'
      expect(isDemoMode()).toBe(false);
    });

    // The isDemoMode function checks window.location.pathname.startsWith('/demo')
    // We verify the function exists and returns a boolean
    it('should return a boolean value', () => {
      const result = isDemoMode();
      expect(typeof result).toBe('boolean');
    });
  });

  describe('mockResponse', () => {
    it('should wrap data in success response', () => {
      const data = { test: 'value' };
      const result = mockResponse(data);
      expect(result).toEqual({ success: true, data: { test: 'value' } });
    });

    it('should wrap array data', () => {
      const data = [1, 2, 3];
      const result = mockResponse(data);
      expect(result).toEqual({ success: true, data: [1, 2, 3] });
    });

    it('should wrap null data', () => {
      const result = mockResponse(null);
      expect(result).toEqual({ success: true, data: null });
    });

    it('should wrap complex object', () => {
      const data = { nested: { value: 123 }, array: [1, 2] };
      const result = mockResponse(data);
      expect(result.success).toBe(true);
      expect(result.data).toEqual(data);
    });
  });

  describe('MOCK_WORLD_BIBLE', () => {
    it('should have characters array', () => {
      expect(Array.isArray(MOCK_WORLD_BIBLE.characters)).toBe(true);
      expect(MOCK_WORLD_BIBLE.characters.length).toBeGreaterThan(0);
    });

    it('should have locations array', () => {
      expect(Array.isArray(MOCK_WORLD_BIBLE.locations)).toBe(true);
      expect(MOCK_WORLD_BIBLE.locations.length).toBeGreaterThan(0);
    });

    it('should have factions array', () => {
      expect(Array.isArray(MOCK_WORLD_BIBLE.factions)).toBe(true);
      expect(MOCK_WORLD_BIBLE.factions.length).toBeGreaterThan(0);
    });

    it('should have props array', () => {
      expect(Array.isArray(MOCK_WORLD_BIBLE.props)).toBe(true);
      expect(MOCK_WORLD_BIBLE.props.length).toBeGreaterThan(0);
    });

    it('characters should have required fields', () => {
      const char = MOCK_WORLD_BIBLE.characters[0];
      expect(char).toHaveProperty('id');
      expect(char).toHaveProperty('name');
      expect(char).toHaveProperty('type');
      expect(char).toHaveProperty('role');
      expect(char).toHaveProperty('description');
      expect(char).toHaveProperty('color');
    });
  });

  describe('MOCK_CONTEXT_STATS', () => {
    it('should have nodeCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.nodeCount).toBe('number');
    });

    it('should have edgeCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.edgeCount).toBe('number');
    });

    it('should have characterCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.characterCount).toBe('number');
    });

    it('should have locationCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.locationCount).toBe('number');
    });

    it('should have plotPointCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.plotPointCount).toBe('number');
    });

    it('should have factionCount', () => {
      expect(typeof MOCK_CONTEXT_STATS.factionCount).toBe('number');
    });
  });

  describe('MOCK_CONTEXT_GRAPH', () => {
    it('should have nodes array', () => {
      expect(Array.isArray(MOCK_CONTEXT_GRAPH.nodes)).toBe(true);
      expect(MOCK_CONTEXT_GRAPH.nodes.length).toBeGreaterThan(0);
    });

    it('should have edges array', () => {
      expect(Array.isArray(MOCK_CONTEXT_GRAPH.edges)).toBe(true);
      expect(MOCK_CONTEXT_GRAPH.edges.length).toBeGreaterThan(0);
    });

    it('nodes should have required fields', () => {
      const node = MOCK_CONTEXT_GRAPH.nodes[0];
      expect(node).toHaveProperty('id');
      expect(node).toHaveProperty('type');
      expect(node).toHaveProperty('label');
    });

    it('edges should have required fields', () => {
      const edge = MOCK_CONTEXT_GRAPH.edges[0];
      expect(edge).toHaveProperty('source');
      expect(edge).toHaveProperty('target');
      expect(edge).toHaveProperty('type');
    });
  });
});

