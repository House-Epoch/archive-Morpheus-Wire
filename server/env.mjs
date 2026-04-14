import 'dotenv/config';

const port = Number.parseInt(process.env.PORT ?? '8080', 10);
const publicAppUrl = process.env.PUBLIC_APP_URL ?? `http://localhost:${port}`;

export const env = {
  port,
  publicAppUrl,
  supportEmail: process.env.SUPPORT_EMAIL ?? 'info@houseepoch.com',
  lockoutMessage:
    process.env.LOCKOUT_MESSAGE ??
    'Access to the Morpheuse Wire directory is locked until an admin or trial grant is approved.',
  supabaseUrl: process.env.SUPABASE_URL ?? '',
  supabaseAnonKey: process.env.VITE_SUPABASE_ANON_KEY ?? '',
  supabaseServiceRoleKey: process.env.SUPABASE_SERVICE_ROLE_KEY ?? '',
  projectAssetBucket: process.env.SUPABASE_PROJECT_ASSET_BUCKET ?? 'project-assets',
  superAdminEmails: (
    process.env.SUPER_ADMIN_EMAILS ?? 'nikoles@houseepoch.com,thrivingnik@gmail.com'
  )
    .split(',')
    .map((email) => email.trim().toLowerCase())
    .filter(Boolean),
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
