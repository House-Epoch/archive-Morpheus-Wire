/**
 * Shared Mapcog semantic/syntax error types.
 */

function slug(value) {
  return (
    String(value)
      .toLowerCase()
      .replace(/[^a-z0-9]+/gu, '-')
      .replace(/^-+|-+$/gu, '')
      .slice(0, 48) || 'invalid'
  );
}

export class MapcogSemanticError extends Error {
  constructor(message, code = 'MCG200', site = 'DOC', suggestion = null) {
    super(message);
    this.name = 'MapcogSemanticError';
    this.code = code;
    this.repairLine =
      'E ' + site + ' ' + slug(code) + ' msg=' + slug(message) + (suggestion ? ' sugg=' + suggestion : '');
  }
}

export const MtlSemanticError = MapcogSemanticError;

export function fail(message, code = 'MCG200', site = 'DOC', suggestion = null) {
  throw new MapcogSemanticError(message, code, site, suggestion);
}
