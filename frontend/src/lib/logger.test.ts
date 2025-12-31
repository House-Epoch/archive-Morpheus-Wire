/**
 * Tests for the logger utility.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { createLogger } from './logger';

describe('Logger', () => {
  let consoleSpy: {
    debug: ReturnType<typeof vi.spyOn>;
    info: ReturnType<typeof vi.spyOn>;
    warn: ReturnType<typeof vi.spyOn>;
    error: ReturnType<typeof vi.spyOn>;
  };

  beforeEach(() => {
    consoleSpy = {
      debug: vi.spyOn(console, 'debug').mockImplementation(() => {}),
      info: vi.spyOn(console, 'info').mockImplementation(() => {}),
      warn: vi.spyOn(console, 'warn').mockImplementation(() => {}),
      error: vi.spyOn(console, 'error').mockImplementation(() => {}),
    };
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe('createLogger', () => {
    it('should create a logger with the given context', () => {
      const logger = createLogger('test-context');
      expect(logger).toBeDefined();
    });

    it('should log debug messages', () => {
      const logger = createLogger('test');
      logger.debug('debug message');
      expect(consoleSpy.debug).toHaveBeenCalled();
    });

    it('should log info messages', () => {
      const logger = createLogger('test');
      logger.info('info message');
      expect(consoleSpy.info).toHaveBeenCalled();
    });

    it('should log warning messages', () => {
      const logger = createLogger('test');
      logger.warn('warning message');
      expect(consoleSpy.warn).toHaveBeenCalled();
    });

    it('should log error messages', () => {
      const logger = createLogger('test');
      logger.error('error message');
      expect(consoleSpy.error).toHaveBeenCalled();
    });

    it('should log with additional data', () => {
      const logger = createLogger('test');
      const testData = { foo: 'bar' };
      logger.info('message with data', testData);
      expect(consoleSpy.info).toHaveBeenCalled();
    });
  });

  describe('child logger', () => {
    it('should create a child logger with combined context', () => {
      const parentLogger = createLogger('parent');
      const childLogger = parentLogger.child('child');
      expect(childLogger).toBeDefined();
    });
  });

  describe('performance timing', () => {
    it('should measure execution time', async () => {
      const logger = createLogger('perf-test');
      const endTimer = logger.time('test-operation');

      // Simulate some work
      await new Promise((resolve) => setTimeout(resolve, 10));

      endTimer();
      expect(consoleSpy.debug).toHaveBeenCalled();
    });
  });
});
