export const PROJECT_DIRECTORY_LOAD_ERROR =
  'Could not load your projects. Refresh to try again.';

/** Clear only the directory transport error after a later refresh succeeds. */
export function clearRecoveredProjectDirectoryError(
  current: string | null,
): string | null {
  return current === PROJECT_DIRECTORY_LOAD_ERROR ? null : current;
}
