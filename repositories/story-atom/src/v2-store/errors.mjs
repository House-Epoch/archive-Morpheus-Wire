/**
 * Structured errors and Postgres SQLSTATE mappings for story-atom v2 store.
 */

export class StoreError extends Error {
  /**
   * @param {string} code
   * @param {string} message
   * @param {{
   *   httpStatus?: number,
   *   detail?: unknown,
   *   expectedRevision?: number,
   *   actualRevision?: number,
   *   errors?: unknown[],
   * }} [options]
   */
  constructor(code, message, options = {}) {
    super(message);
    this.name = 'StoreError';
    this.code = code;
    this.httpStatus = options.httpStatus ?? 400;
    if (options.detail !== undefined) this.detail = options.detail;
    if (options.expectedRevision !== undefined) this.expectedRevision = options.expectedRevision;
    if (options.actualRevision !== undefined) this.actualRevision = options.actualRevision;
    if (options.errors !== undefined) this.errors = options.errors;
  }
}

/**
 * Maps PostgreSQL / RLS / epoch-fence exceptions into deterministic StoreError instances.
 * @param {unknown} err
 * @returns {Error}
 */
export function mapPgError(err) {
  if (err instanceof StoreError) return err;
  const pgErr = /** @type {any} */ (err);
  const code = pgErr?.code;
  const message = String(pgErr?.message || err);

  if (code === '40001' || /stale_authority_epoch/i.test(message)) {
    return new StoreError('stale_authority_epoch', message, { httpStatus: 409 });
  }
  const lifecycleMatch = message.match(/fence_lifecycle_blocked:([a-z_]+)/i);
  if (code === 'P0001' && lifecycleMatch) {
    return new StoreError('fence_lifecycle_blocked', message, {
      httpStatus: 423,
      detail: { lifecycleState: lifecycleMatch[1] },
    });
  }
  if (code === 'P0001' && /fence_missing/i.test(message)) {
    return new StoreError('fence_missing', message, { httpStatus: 404 });
  }
  if (code === '23505') {
    return new StoreError('unique_violation', message, { httpStatus: 409 });
  }
  if (code === '23514') {
    return new StoreError('constraint_violation', message, { httpStatus: 422 });
  }
  if (code === '42501') {
    return new StoreError('rls_denied', message, { httpStatus: 403 });
  }
  return err instanceof Error ? err : new Error(message);
}
