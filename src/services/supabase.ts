import { createClient } from '@supabase/supabase-js';

const supabaseUrl = process.env.SUPABASE_URL;
const supabaseServiceKey = process.env.SUPABASE_SERVICE_KEY;

if (!supabaseUrl || !supabaseServiceKey) {
  console.warn('SUPABASE_URL or SUPABASE_SERVICE_KEY not set — image storage will be unavailable');
}

export const supabase = createClient(
  supabaseUrl || '',
  supabaseServiceKey || '',
);
