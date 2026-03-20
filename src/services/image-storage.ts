import { v4 as uuidv4 } from 'uuid';
import { supabase } from './supabase.js';

const BUCKETS = ['entity-images', 'project-covers', 'generated', 'legends', 'dialogue-audio', 'action-videos'] as const;
type BucketName = (typeof BUCKETS)[number];

const MIME_TO_EXT: Record<string, string> = {
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'image/webp': '.webp',
  'image/gif': '.gif',
};

function extFromMime(mimeType: string): string {
  return MIME_TO_EXT[mimeType] || '.png';
}

/** Ensure all required storage buckets exist (call once at startup). */
export async function ensureBuckets(): Promise<void> {
  const { data: existing } = await supabase.storage.listBuckets();
  const existingNames = new Set(existing?.map((b) => b.name) || []);

  for (const bucket of BUCKETS) {
    if (!existingNames.has(bucket)) {
      await supabase.storage.createBucket(bucket, { public: true });
    }
  }
}

/** Upload an entity reference/profile image. Returns public URL. */
export async function uploadEntityImage(
  entityId: string,
  file: Buffer,
  mimeType: string,
): Promise<string> {
  const ext = extFromMime(mimeType);
  const path = `${entityId}/${uuidv4()}${ext}`;
  const { error } = await supabase.storage
    .from('entity-images')
    .upload(path, file, { contentType: mimeType, upsert: true });
  if (error) throw new Error(`Entity image upload failed: ${error.message}`);
  return getImageUrl('entity-images', path);
}

/** Upload a project cover image. Returns public URL. */
export async function uploadProjectCover(
  projectId: string,
  file: Buffer,
  mimeType: string,
): Promise<string> {
  const ext = extFromMime(mimeType);
  const path = `${projectId}/${uuidv4()}${ext}`;
  const { error } = await supabase.storage
    .from('project-covers')
    .upload(path, file, { contentType: mimeType, upsert: false });
  if (error) throw new Error(`Project cover upload failed: ${error.message}`);
  return getImageUrl('project-covers', path);
}

/** Upload a generated scene/frame image. Returns public URL. */
export async function uploadGeneratedImage(
  sourceId: string,
  pointId: string,
  file: Buffer,
): Promise<string> {
  const path = `${sourceId}/${pointId}/${uuidv4()}.png`;
  const { error } = await supabase.storage
    .from('generated')
    .upload(path, file, { contentType: 'image/png', upsert: false });
  if (error) throw new Error(`Generated image upload failed: ${error.message}`);
  return getImageUrl('generated', path);
}

/** Upload a generated video. Returns public URL. */
export async function uploadVideo(
  sourceId: string,
  pointId: string,
  file: Buffer,
  ext: string = '.mp4',
): Promise<string> {
  const path = `${sourceId}/${pointId}/${uuidv4()}${ext}`;
  const { error } = await supabase.storage
    .from('action-videos')
    .upload(path, file, { contentType: 'video/mp4', upsert: false });
  if (error) throw new Error(`Video upload failed: ${error.message}`);
  return getImageUrl('action-videos', path);
}

/** Upload a reference image (entity portrait, scene frame, or standalone). Returns public URL.
 *  contextKey becomes the filename — e.g. "draft_rough_S1_Sc3_B2" → references/{sourceId}/draft_rough_S1_Sc3_B2.jpg
 *  Uses upsert so re-generations overwrite the same path (no duplicate clutter). */
export async function uploadReferenceImage(
  sourceId: string,
  contextKey: string,
  file: Buffer,
  mimeType: string,
): Promise<string> {
  const ext = extFromMime(mimeType);
  const path = `references/${sourceId}/${contextKey}${ext}`;
  const { error } = await supabase.storage
    .from('generated')
    .upload(path, file, { contentType: mimeType, upsert: true });
  if (error) throw new Error(`Reference image upload failed: ${error.message}`);
  return getImageUrl('generated', path);
}

/** Upload/overwrite the master glyph legend PNG. Returns public URL. */
export async function uploadLegend(
  projectId: string,
  file: Buffer,
): Promise<string> {
  const path = `${projectId}/master_glyph.png`;
  const { error } = await supabase.storage
    .from('legends')
    .upload(path, file, { contentType: 'image/png', upsert: true });
  if (error) throw new Error(`Legend upload failed: ${error.message}`);
  return getImageUrl('legends', path);
}

/** Get the public URL for a stored image. */
export function getImageUrl(bucket: string, path: string): string {
  const { data } = supabase.storage.from(bucket).getPublicUrl(path);
  return data.publicUrl;
}

/** Delete an image from storage. */
export async function deleteImage(bucket: string, path: string): Promise<void> {
  const { error } = await supabase.storage.from(bucket).remove([path]);
  if (error) throw new Error(`Image delete failed: ${error.message}`);
}

/** Download an image from URL and return as base64 data URI (for Replicate API). */
export async function loadImageAsDataUri(url: string): Promise<string> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed to fetch image: ${res.status}`);
  const contentType = res.headers.get('content-type') || 'image/png';
  const buffer = Buffer.from(await res.arrayBuffer());
  const base64 = buffer.toString('base64');
  return `data:${contentType};base64,${base64}`;
}
