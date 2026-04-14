import 'dotenv/config';

const port = Number.parseInt(process.env.PORT ?? '8080', 10);
const publicAppUrl =
  process.env.PUBLIC_APP_URL ??
  (process.env.RAILWAY_PUBLIC_DOMAIN
    ? `https://${process.env.RAILWAY_PUBLIC_DOMAIN}`
    : `http://localhost:${port}`);

export const env = {
  port,
  publicAppUrl,
  serviceMode: process.env.SERVICE_MODE ?? 'web',
  enableInlineWorker: /^true$/i.test(process.env.ENABLE_INLINE_WORKER ?? 'false'),
  supportEmail: process.env.SUPPORT_EMAIL ?? 'info@houseepoch.com',
  lockoutMessage:
    process.env.LOCKOUT_MESSAGE ??
    'Access to the Morpheuse Wire directory is locked until an admin or trial grant is approved.',
  supabaseUrl: process.env.SUPABASE_URL ?? '',
  supabaseAnonKey: process.env.VITE_SUPABASE_ANON_KEY ?? '',
  supabaseServiceRoleKey: process.env.SUPABASE_SERVICE_ROLE_KEY ?? '',
  projectAssetBucket: process.env.SUPABASE_PROJECT_ASSET_BUCKET ?? 'project-assets',
  assetPublicUrls: /^true$/i.test(process.env.SUPABASE_ASSET_PUBLIC_URLS ?? 'false'),
  assetSignedUrlTtlSeconds: Number.parseInt(
    process.env.SUPABASE_ASSET_SIGNED_URL_TTL_SECONDS ?? '3600',
    10,
  ),
  assetCacheControl: process.env.SUPABASE_ASSET_CACHE_CONTROL ?? '3600',
  superAdminEmails: (
    process.env.SUPER_ADMIN_EMAILS ?? 'nikoles@houseepoch.com,thrivingnik@gmail.com'
  )
    .split(',')
    .map((email) => email.trim().toLowerCase())
    .filter(Boolean),
  defaultPageSize: Number.parseInt(process.env.DEFAULT_PAGE_SIZE ?? '25', 10),
  maxPageSize: Number.parseInt(process.env.MAX_PAGE_SIZE ?? '100', 10),
  contactRateLimitMax: Number.parseInt(process.env.CONTACT_RATE_LIMIT_MAX ?? '5', 10),
  contactRateLimitWindowSeconds: Number.parseInt(
    process.env.CONTACT_RATE_LIMIT_WINDOW_SECONDS ?? '3600',
    10,
  ),
  betaSignupRateLimitMax: Number.parseInt(process.env.BETA_SIGNUP_RATE_LIMIT_MAX ?? '3', 10),
  betaSignupRateLimitWindowSeconds: Number.parseInt(
    process.env.BETA_SIGNUP_RATE_LIMIT_WINDOW_SECONDS ?? '86400',
    10,
  ),
  projectCreateRateLimitMax: Number.parseInt(process.env.PROJECT_CREATE_RATE_LIMIT_MAX ?? '10', 10),
  projectCreateRateLimitWindowSeconds: Number.parseInt(
    process.env.PROJECT_CREATE_RATE_LIMIT_WINDOW_SECONDS ?? '3600',
    10,
  ),
  coverUploadRateLimitMax: Number.parseInt(process.env.COVER_UPLOAD_RATE_LIMIT_MAX ?? '20', 10),
  coverUploadRateLimitWindowSeconds: Number.parseInt(
    process.env.COVER_UPLOAD_RATE_LIMIT_WINDOW_SECONDS ?? '3600',
    10,
  ),
  workerPollIntervalMs: Number.parseInt(process.env.WORKER_POLL_INTERVAL_MS ?? '5000', 10),
  workerBatchSize: Number.parseInt(process.env.WORKER_BATCH_SIZE ?? '10', 10),
  workerStaleJobSeconds: Number.parseInt(process.env.WORKER_STALE_JOB_SECONDS ?? '600', 10),
  workerPruneEveryCycles: Number.parseInt(process.env.WORKER_PRUNE_EVERY_CYCLES ?? '60', 10),
  workerName: process.env.WORKER_NAME ?? `${process.env.SERVICE_MODE ?? 'web'}-${process.pid}`,
};

export function assertServerEnv() {
  const missing = [];
  if (!env.supabaseUrl) missing.push('SUPABASE_URL');
  if (!env.supabaseAnonKey) missing.push('VITE_SUPABASE_ANON_KEY');
  if (!env.supabaseServiceRoleKey) missing.push('SUPABASE_SERVICE_ROLE_KEY');
  if (missing.length > 0) {
    throw new Error(`Missing required environment variables: ${missing.join(', ')}`);
  }
}
