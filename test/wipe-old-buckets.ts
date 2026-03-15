import 'dotenv/config';
import { createClient } from '@supabase/supabase-js';

const sb = createClient(process.env.SUPABASE_URL!, process.env.SUPABASE_SERVICE_KEY!);
const old = ['frames', 'references', 'edited', 'project-files', 'generated-images', 'avatars', 'images'];

async function main() {
  for (const b of old) {
    const { data: files } = await sb.storage.from(b).list('', { limit: 1000 });
    if (files && files.length > 0) {
      const paths = files.map(f => f.name);
      await sb.storage.from(b).remove(paths);
      console.log('Emptied', b, paths.length, 'files');
    }
    const { error } = await sb.storage.deleteBucket(b);
    console.log(error ? `Skip ${b}: ${error.message}` : `Deleted ${b}`);
  }
  const { data } = await sb.storage.listBuckets();
  console.log('Remaining:', data?.map(b => b.name));
}

main().catch(console.error);
