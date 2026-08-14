import { describe, expect, it } from 'vitest';
import {
  clearRecoveredProjectDirectoryError,
  PROJECT_DIRECTORY_LOAD_ERROR,
} from './projectDirectoryRecovery';

describe('project directory recovery', () => {
  it('clears a stale directory error after a successful refresh', () => {
    expect(clearRecoveredProjectDirectoryError(PROJECT_DIRECTORY_LOAD_ERROR)).toBeNull();
  });

  it('preserves errors from unrelated user actions', () => {
    expect(clearRecoveredProjectDirectoryError('Could not upload that cover. Try again.')).toBe(
      'Could not upload that cover. Try again.',
    );
  });
});
