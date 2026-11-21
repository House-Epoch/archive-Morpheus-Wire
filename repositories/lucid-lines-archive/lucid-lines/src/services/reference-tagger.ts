/**
 * Reference Tagger — labels reference images with entity tags using Sharp.
 *
 * Port of Project Greenlight's references.py `add_label_to_image` into
 * Sharp + SVG overlay (no Pillow, no canvas, no external fonts).
 */

import sharp from 'sharp';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { referenceImages, entities, sources } from '../db/schema.js';
import { supabase } from './supabase.js';
import { getTagDisplayName } from '../lib/tags.js';

export interface TagLabelOptions {
  position: 'top' | 'bottom';
  color: string;
  fontSizePct: number;
  pillOpacity: number;
}

const DEFAULTS: TagLabelOptions = {
  position: 'top',
  color: '#39FF14',
  fontSizePct: 0.042,
  pillOpacity: 0.63,
};

/**
 * Overlay a label pill onto an image buffer using Sharp + SVG composite.
 *
 * Design: neon green uppercase text on a semi-transparent dark rounded pill,
 * horizontally centered at the top (or bottom) of the image.
 */
export async function tagReferenceImage(
  imageBuffer: Buffer,
  tag: string,
  options?: Partial<TagLabelOptions>,
): Promise<Buffer> {
  const opts = { ...DEFAULTS, ...options };
  const displayName = getTagDisplayName(tag).toUpperCase();

  // Get image dimensions
  const metadata = await sharp(imageBuffer).metadata();
  const imgW = metadata.width!;
  const imgH = metadata.height!;

  // Font size: percentage of image height (default 4.2% ≈ 6% * 0.7)
  const fontSize = Math.max(16, Math.round(imgH * opts.fontSizePct));

  // Approximate text width: ~0.6 * fontSize per character (sans-serif estimate)
  const charWidth = fontSize * 0.6;
  const textWidth = displayName.length * charWidth;

  // Pill dimensions
  const padX = Math.max(12, Math.round(fontSize / 3));
  const padY = Math.max(6, Math.round(fontSize / 5));
  const pillW = Math.round(textWidth + 2 * padX);
  const pillH = Math.round(fontSize + 2 * padY);
  const pillR = Math.max(8, Math.round(fontSize / 3));

  // Position
  const margin = Math.max(12, Math.round(imgH * 0.02));
  const pillX = Math.round((imgW - pillW) / 2);
  const pillY = opts.position === 'top' ? margin : imgH - margin - pillH;

  // Background opacity as 0-255 int
  const bgAlpha = Math.round(opts.pillOpacity * 255);

  // Build SVG overlay at full image size
  const svg = `<svg width="${imgW}" height="${imgH}" xmlns="http://www.w3.org/2000/svg">
  <rect x="${pillX}" y="${pillY}" width="${pillW}" height="${pillH}"
        rx="${pillR}" ry="${pillR}" fill="rgb(0,0,0)" fill-opacity="${(bgAlpha / 255).toFixed(2)}" />
  <text x="${pillX + pillW / 2}" y="${pillY + padY + fontSize * 0.82}"
        font-family="sans-serif" font-size="${fontSize}" fill="${opts.color}"
        text-anchor="middle" dominant-baseline="auto"
        font-weight="600" letter-spacing="0.5">${escapeXml(displayName)}</text>
</svg>`;

  const result = await sharp(imageBuffer)
    .composite([{ input: Buffer.from(svg), top: 0, left: 0 }])
    .toBuffer();

  return result;
}

/**
 * Tag all untagged reference images for a project's source.
 */
export async function tagAllReferences(
  projectId: string,
): Promise<{ tagged: number; failed: number; skipped: number }> {
  // Get all reference images scoped to this project (join through sources)
  const refs = await db
    .select({
      id: referenceImages.id,
      imageUrl: referenceImages.imageUrl,
      entityId: referenceImages.entityId,
      isTagged: referenceImages.isTagged,
    })
    .from(referenceImages)
    .innerJoin(
      entities,
      eq(referenceImages.entityId, entities.id),
    )
    .innerJoin(
      sources,
      eq(referenceImages.sourceId, sources.id),
    )
    .where(eq(sources.projectId, projectId));
  const counts = { tagged: 0, failed: 0, skipped: 0 };

  for (const ref of refs) {
    if (ref.isTagged) {
      counts.skipped++;
      continue;
    }

    try {
      const success = await tagSingleReference(ref.id);
      if (success) counts.tagged++;
      else counts.failed++;
    } catch {
      counts.failed++;
    }
  }

  return counts;
}

/**
 * Tag a single reference image by its ID.
 * Downloads from Supabase, applies label, re-uploads, updates DB.
 */
export async function tagSingleReference(
  referenceImageId: string,
): Promise<boolean> {
  // Fetch the reference image record with its entity
  const [ref] = await db
    .select({
      id: referenceImages.id,
      imageUrl: referenceImages.imageUrl,
      entityId: referenceImages.entityId,
      isTagged: referenceImages.isTagged,
    })
    .from(referenceImages)
    .where(eq(referenceImages.id, referenceImageId))
    .limit(1);

  if (!ref) return false;
  if (ref.isTagged) return true; // already tagged

  if (!ref.entityId) return false; // no entity to label with

  // Get the entity tag
  const [entity] = await db
    .select({ tag: entities.tag })
    .from(entities)
    .where(eq(entities.id, ref.entityId))
    .limit(1);

  if (!entity?.tag) return false;

  // Download the image from its URL
  const res = await fetch(ref.imageUrl);
  if (!res.ok) return false;
  const imageBuffer = Buffer.from(await res.arrayBuffer());

  // Apply label
  const taggedBuffer = await tagReferenceImage(imageBuffer, entity.tag);

  // Backup original: copy to originals/ path before overwriting
  const storagePath = extractStoragePath(ref.imageUrl);
  if (!storagePath) return false;

  const pathParts = storagePath.split('/');
  const fileName = pathParts.pop()!;
  const dirPath = pathParts.join('/');
  const originalPath = `${dirPath}/originals/${fileName}`;

  // Upload original to backup path
  await supabase.storage
    .from('generated')
    .upload(originalPath, imageBuffer, {
      contentType: 'image/png',
      upsert: true,
    });

  const { data: originalUrlData } = supabase.storage
    .from('generated')
    .getPublicUrl(originalPath);

  // Upload tagged version to main path
  const { error } = await supabase.storage
    .from('generated')
    .upload(storagePath, taggedBuffer, {
      contentType: 'image/png',
      upsert: true,
    });

  if (error) return false;

  // Mark as tagged in DB, preserve original URL
  await db
    .update(referenceImages)
    .set({
      isTagged: true,
      taggedAt: new Date(),
      originalUrl: originalUrlData.publicUrl,
    })
    .where(eq(referenceImages.id, referenceImageId));

  return true;
}

/** Escape special XML characters for safe SVG embedding. */
function escapeXml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

/**
 * Extract the storage path from a Supabase public URL.
 * URL format: .../storage/v1/object/public/generated/references/sourceId/file.png
 */
function extractStoragePath(url: string): string | null {
  const marker = '/object/public/generated/';
  const idx = url.indexOf(marker);
  if (idx === -1) return null;
  return url.slice(idx + marker.length);
}
