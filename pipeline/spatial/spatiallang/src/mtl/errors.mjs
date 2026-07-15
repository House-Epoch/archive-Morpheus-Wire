/**
 * Shared SpatialLang semantic/syntax error types.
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

export class SpatialLangSemanticError extends Error {
  constructor(message, code = 'MCG200', site = 'DOC', suggestion = null) {
    super(message);
    this.name = 'SpatialLangSemanticError';
    this.code = code;
    this.site = site;
    this.suggestion = suggestion;
    this.repairLine =
      'E! ' + site + ' ' + slug(code) + ' msg=' + slug(message) + (suggestion ? ' sugg=' + suggestion : '');
  }
}

export const MtlSemanticError = SpatialLangSemanticError;

export function fail(message, code = 'MCG200', site = 'DOC', suggestion = null) {
  throw new SpatialLangSemanticError(message, code, site, suggestion);
}
