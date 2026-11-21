import 'dotenv/config';
import { createClient } from '@supabase/supabase-js';
import { readFileSync } from 'fs';

const SUPABASE_URL = process.env.SUPABASE_URL!;
const SUPABASE_SERVICE_KEY = process.env.SUPABASE_SERVICE_KEY!;

if (!SUPABASE_URL || !SUPABASE_SERVICE_KEY) {
  console.error('Missing SUPABASE_URL or SUPABASE_SERVICE_KEY in .env');
  process.exit(1);
}

const supabase = createClient(SUPABASE_URL, SUPABASE_SERVICE_KEY);

const BUCKETS = ['entity-images', 'project-covers', 'generated', 'legends'] as const;

async function emptyBucket(name: string) {
  // List and remove all files recursively
  const { data: files, error } = await supabase.storage.from(name).list('', { limit: 1000 });
  if (error) {
    console.log(`  Could not list files in ${name}: ${error.message}`);
    return;
  }
  if (!files || files.length === 0) {
    console.log(`  ${name} is already empty`);
    return;
  }

  // Handle nested folders by listing recursively
  for (const item of files) {
    if (item.id === null) {
      // It's a folder — list its contents
      const { data: nested } = await supabase.storage.from(name).list(item.name, { limit: 1000 });
      if (nested && nested.length > 0) {
        const paths = nested.map(f => `${item.name}/${f.name}`);
        await supabase.storage.from(name).remove(paths);
        console.log(`  Removed ${paths.length} files from ${name}/${item.name}/`);
      }
    }
  }

  // Remove top-level files
  const topFiles = files.filter(f => f.id !== null).map(f => f.name);
  if (topFiles.length > 0) {
    await supabase.storage.from(name).remove(topFiles);
    console.log(`  Removed ${topFiles.length} top-level files from ${name}`);
  }
}

async function main() {
  console.log(`Connecting to Supabase: ${SUPABASE_URL}\n`);

  // 1. List existing buckets
  const { data: existing, error: listErr } = await supabase.storage.listBuckets();
  if (listErr) {
    console.error('Failed to list buckets:', listErr.message);
    process.exit(1);
  }
  console.log('Existing buckets:', existing?.map(b => b.name) || []);

  // 2. Empty and delete existing target buckets
  for (const bucket of BUCKETS) {
    const found = existing?.find(b => b.name === bucket);
    if (found) {
      console.log(`\nEmptying bucket: ${bucket}`);
      await emptyBucket(bucket);
      const { error: delErr } = await supabase.storage.deleteBucket(bucket);
      if (delErr) {
        console.error(`  Failed to delete ${bucket}: ${delErr.message}`);
      } else {
        console.log(`  Deleted bucket: ${bucket}`);
      }
    }
  }

  // 3. Create fresh public buckets
  console.log('\nCreating fresh buckets...');
  for (const bucket of BUCKETS) {
    const { error: createErr } = await supabase.storage.createBucket(bucket, { public: true });
    if (createErr) {
      console.error(`  Failed to create ${bucket}: ${createErr.message}`);
    } else {
      console.log(`  Created: ${bucket}`);
    }
  }

  // 4. Upload Core Legend PNG
  const legendPath = '/home/nikoles16/Documents/Glyphic_breadcrumb_rag/Core Legend/master_glyph.png';
  console.log('\nUploading master_glyph.png to legends/master_glyph.png...');
  const file = readFileSync(legendPath);
  const { error: uploadErr } = await supabase.storage
    .from('legends')
    .upload('master_glyph.png', file, { contentType: 'image/png', upsert: true });

  if (uploadErr) {
    console.error('Upload failed:', uploadErr.message);
  } else {
    const { data } = supabase.storage.from('legends').getPublicUrl('master_glyph.png');
    console.log('Upload successful!');
    console.log('Public URL:', data.publicUrl);
  }

  // 5. Final verification — list all buckets
  const { data: final } = await supabase.storage.listBuckets();
  console.log('\nFinal bucket state:', final?.map(b => `${b.name} (public: ${b.public})`));

  // 6. Verify ensureBuckets() compatibility
  console.log('\nVerifying ensureBuckets() from image-storage service...');
  // Set env vars for the service module
  const { ensureBuckets } = await import('../src/services/image-storage.js');
  await ensureBuckets();
  console.log('ensureBuckets() completed successfully — service is connected.\n');
}

main().catch(err => {
  console.error('Fatal error:', err);
  process.exit(1);
});
