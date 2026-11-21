import type { ExecutionResult } from '../types/interaction.js';
export type CallStatus = 'ok' | 'needs_auth' | 'error';
/**
 * Classifies a finished call so provider failures are never passed through as
 * model output. On failure, `text` is emptied and the reason moves to `error`.
 */
export declare function classifyOutcome(result: ExecutionResult): ExecutionResult;
//# sourceMappingURL=outcome.d.ts.map