/**
 * Tests for API client functions
 */

import {
  projectApi,
  worldBibleApi,
  narrativeApi,
  contextApi,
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

describe('API Client', () => {
  beforeEach(() => {
    mockFetch.mockClear();
  });

  describe('projectApi', () => {
    describe('list', () => {
      it('should call fetch with correct URL', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: [] }),
        });

        await projectApi.list();

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/projects'),
          expect.objectContaining({
            headers: expect.objectContaining({
              'Content-Type': 'application/json',
            }),
          })
        );
      });
    });

    describe('create', () => {
      it('should call fetch with POST method and body', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: { id: '123' } }),
        });

        await projectApi.create('Test Project', 'Description');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/projects'),
          expect.objectContaining({
            method: 'POST',
            body: JSON.stringify({ name: 'Test Project', description: 'Description' }),
          })
        );
      });
    });

    describe('get', () => {
      it('should call fetch with project ID in URL', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        await projectApi.get('project-123');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/projects/project-123'),
          expect.any(Object)
        );
      });
    });

    describe('update', () => {
      it('should call fetch with PUT method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true, data: {} }),
        });

        await projectApi.update('project-123', { name: 'Updated' });

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/projects/project-123'),
          expect.objectContaining({
            method: 'PUT',
            body: JSON.stringify({ name: 'Updated' }),
          })
        );
      });
    });

    describe('delete', () => {
      it('should call fetch with DELETE method', async () => {
        mockFetch.mockResolvedValueOnce({
          ok: true,
          json: () => Promise.resolve({ success: true }),
        });

        await projectApi.delete('project-123');

        expect(mockFetch).toHaveBeenCalledWith(
          expect.stringContaining('/projects/project-123'),
          expect.objectContaining({
            method: 'DELETE',
          })
        );
      });
    });
  });

  describe('error handling', () => {
    it('should throw error on non-ok response', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 404,
        json: () => Promise.resolve({ detail: 'Not found' }),
      });

      await expect(projectApi.get('invalid-id')).rejects.toThrow('Not found');
    });

    it('should throw generic error when no detail provided', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: () => Promise.resolve({}),
      });

      await expect(projectApi.get('invalid-id')).rejects.toThrow('API Error: 500');
    });

    it('should handle JSON parse error', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: () => Promise.reject(new Error('Invalid JSON')),
      });

      await expect(projectApi.get('invalid-id')).rejects.toThrow('API Error: 500');
    });
  });
});

