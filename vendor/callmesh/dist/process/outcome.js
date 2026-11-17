"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.classifyOutcome = classifyOutcome;
const AUTH_PATTERNS = [
    /no credential configured/i,
    /not (signed|logged) in/i,
    /\bunauthenticated\b/i,
    /not authenticated/i,
    /please (log ?in|sign ?in|run .*login)/i,
    /invalid api key|api key (is )?(missing|required)/i,
    /authentication (failed|required)/i,
    /oauth token (has )?expired/i,
];
const ERROR_PREFIX = /^\[(Claude|Codex|Agy|Grok|Kimi|Muse) Error\]\s*/i;
/**
 * Classifies a finished call so provider failures are never passed through as
 * model output. On failure, `text` is emptied and the reason moves to `error`.
 */
function classifyOutcome(result) {
    // Drivers and admission layers can report a protocol failure with exit code 0.
    // Reclassification must preserve that explicit evidence on every public path.
    if (result.status === 'error' || result.status === 'needs_auth' || result.error) {
        const needsAuth = result.status === 'needs_auth' || result.error?.kind === 'needs_auth';
        return {
            ...result,
            text: '',
            status: needsAuth ? 'needs_auth' : 'error',
            error: {
                kind: needsAuth ? 'needs_auth' : 'provider_error',
                message: (result.error?.message || 'Provider reported an unsuccessful terminal result').slice(0, 2000),
            },
        };
    }
    const prefixed = ERROR_PREFIX.test(result.text);
    const failedExit = result.exitCode !== null && result.exitCode !== 0;
    const haystack = `${result.rawStderr}\n${prefixed ? result.text : ''}`;
    const needsAuth = AUTH_PATTERNS.some((re) => re.test(haystack));
    if (!prefixed && !failedExit && !needsAuth) {
        return { ...result, status: 'ok' };
    }
    if (!prefixed && !failedExit && result.text.trim().length > 0) {
        // stderr noise (e.g. an MCP server's auth warning) on an otherwise good answer
        return { ...result, status: 'ok' };
    }
    const message = (prefixed ? result.text.replace(ERROR_PREFIX, '') : result.rawStderr || result.text).trim();
    return {
        ...result,
        text: '',
        status: needsAuth ? 'needs_auth' : 'error',
        error: {
            kind: needsAuth ? 'needs_auth' : 'provider_error',
            message: message.slice(0, 2000),
        },
    };
}
//# sourceMappingURL=outcome.js.map