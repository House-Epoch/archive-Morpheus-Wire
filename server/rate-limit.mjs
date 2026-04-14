import { supabaseAdmin } from './supabase.mjs';

function getClientIp(request) {
  const forwardedFor = request.headers['x-forwarded-for'];
  if (typeof forwardedFor === 'string' && forwardedFor.length > 0) {
    return forwardedFor.split(',')[0].trim();
  }
  return request.ip ?? 'unknown';
}

function normalizeRateLimitRecord(data) {
  if (Array.isArray(data)) {
    return data[0] ?? null;
  }
  return data ?? null;
}

export async function enforceRateLimit(request, response, options) {
  const {
    action,
    limit,
    windowSeconds,
    includeAdmins = false,
    identifier = null,
  } = options;

  if (!includeAdmins && (request.viewer.isAdmin || request.viewer.isSuperAdmin)) {
    return;
  }

  const scope = action;
  const subject =
    identifier ??
    [request.viewer.email || 'anonymous', getClientIp(request)].filter(Boolean).join('|');

  const { data, error } = await supabaseAdmin.rpc('consume_rate_limit', {
    p_identifier: subject,
    p_limit: limit,
    p_scope: scope,
    p_window_seconds: windowSeconds,
  });

  if (error) {
    throw new Error(`Unable to enforce rate limit: ${error.message}`);
  }

  const record = normalizeRateLimitRecord(data);
  if (!record) {
    return;
  }

  response.setHeader('X-RateLimit-Limit', String(record.limit_count));
  response.setHeader('X-RateLimit-Remaining', String(record.remaining));
  response.setHeader('X-RateLimit-Reset', new Date(record.reset_at).toISOString());

  if (!record.allowed) {
    const error = new Error('Rate limit exceeded. Please wait before retrying.');
    error.statusCode = 429;
    error.retryAfterSeconds = Math.max(
      1,
      Math.ceil((new Date(record.reset_at).getTime() - Date.now()) / 1000),
    );
    throw error;
  }
}
