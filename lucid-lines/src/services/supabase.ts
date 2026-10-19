import { createClient } from '@supabase/supabase-js';

const supabaseUrl = process.env.SUPABASE_URL;
const supabaseServiceKey = process.env.SUPABASE_SERVICE_KEY;

if (!supabaseUrl || !supabaseServiceKey) {
  console.warn('SUPABASE_URL or SUPABASE_SERVICE_KEY not set — storage and auth will be unavailable');
}

/** Service-role client — used for storage, admin auth operations, and token verification.
 *  Explicitly set Authorization header so storage operations also use service_role (bypasses RLS). */
export const supabase = createClient(
  supabaseUrl || '',
  supabaseServiceKey || '',
  {
    auth: { autoRefreshToken: false, persistSession: false },
    global: { headers: { Authorization: `Bearer ${supabaseServiceKey}` } },
  },
);
