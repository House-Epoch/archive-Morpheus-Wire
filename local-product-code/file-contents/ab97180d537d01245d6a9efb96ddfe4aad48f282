import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import sharp from 'sharp';
import { validatePromptTextClean } from '@morpheus/contracts';

export const CANONICAL_EXIF_ORIENTATION = 1;
export const DEFAULT_STYLE_BANNER_TEXT = 'STYLE REFERENCE - DO NOT USE';
export const STYLE_BANNER_SUBTEXT =
  'Use only the aesthetic of this image. Stay true to its aesthetic nature, structure and principles: its shading, texture, lighting behavior, color handling and finish.';
export const PREVIS_VIDEO_BANNER_TEXT =
  'REPRESENTATIVE MOTION BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE';
export const BLOCKING_STILL_BANNER_TEXT =
  'REPRESENTATIVE BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE';
export const CONTINUITY_BANNER_TEXT = 'PREVIOUS OUTPUT - CONTINUE FROM';
export const MIN_LEGIBLE_FONT_PX = 14;
export const MIN_CANVAS_WIDTH_PX = 160;
export const MIN_CANVAS_HEIGHT_PX = 120;
export const FONT_VERSION = 'sans-bold-v2';

export const STYLE_SHEET_ENVIRONMENTS = Object.freeze([
  'an interior',
  'a city street',
  'open countryside',
  'a forest',
  'a coastline',
  'a close portrait',
  'a wide landscape',
  'an object close-up',
]);

export const STYLE_SHEET_LIGHTING = Object.freeze([
  'harsh midday sun',
  'overcast daylight',
  'golden hour',
  'blue hour',
  'moonlit night',
  'firelight or candlelight',
  'artificial light',
  'deep shadow',
]);

export const STYLE_SHEET_PRESET_LINES = Object.freeze([
  '1. Maintain the style of @image1: stay true to its aesthetic nature, structure and principles: its shading, texture, lighting behavior, color handling and finish.',
  '2. Make one image that works as a single-image style data set: a collage of separate scenes in a grid, each a different environment under a different light, all in exactly the style of @image1.',
  `3. Environments: ${STYLE_SHEET_ENVIRONMENTS.join(', ')}.`,
  `4. Lighting: ${STYLE_SHEET_LIGHTING.join(', ')}.`,
]);

export const LOCATION_REFERENCE_PRESET_PROMPT =
  'Match the layout, geometry and camera of every view in @image1 exactly; give it the look of @image2.';

const STYLE_SHEET_STORY_LEAK_RE =
  /\b(?:dialogue|spoken|says|whispers|protagonist|antagonist|chapter|scene\s+\d+|tp_\d{4,}|bt_\d{4,})\b/i;

const SUPPORTED_INPUT_FORMATS = new Set(['jpeg', 'png', 'webp', 'tiff', 'avif']);

function makeError(code, message, status = 400, detail = undefined) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  if (detail !== undefined) err.detail = detail;
  return err;
}

export function sha256Hex(bytes) {
  return crypto.createHash('sha256').update(bytes).digest('hex');
}

function escapeXml(str) {
  return String(str ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&apos;',
  }[ch]));
}

export function sanitizeIdentityLabel(label) {
  const normalized = String(label ?? '').trim().replace(/\s+/g, ' ');
  if (!normalized || normalized.length > 100 || /[\x00-\x1f\x7f]/.test(normalized)) {
    throw makeError(
      'invalid_identity_label',
      'Identity label must be 1..100 printable characters without control characters',
      400,
    );
  }
  return normalized;
}

function toBuffer(bytes) {
  if (Buffer.isBuffer(bytes)) return bytes;
  if (bytes instanceof Uint8Array) return Buffer.from(bytes);
  throw makeError('invalid_image_bytes', 'Image bytes must be a Buffer or Uint8Array', 400);
}

/**
 * Fixes S-03 completely: rotates/transposes EXIF orientations 1..8 into canonical
 * EXIF orientation 1 pixel coordinates BEFORE measuring width/height or compositing SVGs.
 * Never mutates the caller's CleanOriginal buffer.
 *
 * @param {Buffer | Uint8Array} bytes
 * @returns {Promise<{
 *   bytes: Buffer,
 *   mimeType: 'image/png',
 *   width: number,
 *   height: number,
 *   orientation: 1,
 *   originalOrientation: number,
 *   originalWidth: number,
 *   originalHeight: number,
 *   format: string,
 *   sha256: string,
 * }>}
 */
export async function normalizeOrientedCanvas(bytes) {
  const input = toBuffer(bytes);
  if (input.length === 0) {
    throw makeError('empty_image_bytes', 'Image bytes cannot be empty', 400);
  }

  let inputMeta;
  try {
    inputMeta = await sharp(input, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
  } catch (err) {
    throw makeError('invalid_reference_image', `Failed to decode image metadata: ${err.message}`, 400);
  }

  if (
    !inputMeta.width ||
    !inputMeta.height ||
    !SUPPORTED_INPUT_FORMATS.has(String(inputMeta.format || '').toLowerCase())
  ) {
    throw makeError(
      'invalid_reference_image',
      `Unsupported or malformed reference image format "${inputMeta.format}"`,
      400,
    );
  }

  const originalOrientation = inputMeta.orientation ?? CANONICAL_EXIF_ORIENTATION;
  if (!Number.isInteger(originalOrientation) || originalOrientation < 1 || originalOrientation > 8) {
    throw makeError(
      'invalid_exif_orientation',
      `EXIF orientation must be an integer 1..8, got ${originalOrientation}`,
      400,
    );
  }

  // .rotate() applies full EXIF orientation (rotations + flips/transposes 1..8)
  // and .withMetadata({ orientation: 1 }) stamps canonical EXIF orientation 1.
  const normalizedBytes = await sharp(input, { failOn: 'error', limitInputPixels: 80_000_000 })
    .rotate()
    .withMetadata({ orientation: CANONICAL_EXIF_ORIENTATION })
    .png()
    .toBuffer();

  const outMeta = await sharp(normalizedBytes, { failOn: 'error' }).metadata();
  if (!outMeta.width || !outMeta.height || outMeta.orientation !== CANONICAL_EXIF_ORIENTATION) {
    throw makeError(
      'exif_normalization_failed',
      `Expected canonical EXIF orientation 1 after normalization, got ${outMeta.orientation}`,
      500,
    );
  }

  return {
    bytes: normalizedBytes,
    mimeType: 'image/png',
    width: outMeta.width,
    height: outMeta.height,
    orientation: CANONICAL_EXIF_ORIENTATION,
    originalOrientation,
    originalWidth: inputMeta.width,
    originalHeight: inputMeta.height,
    format: inputMeta.format,
    sha256: sha256Hex(normalizedBytes),
  };
}

/**
 * Verifies post-scale pixel legibility (`>= 14px` by default) and canvas containment.
 *
 * @param {{
 *   fontSizePx: number,
 *   sourceWidth: number,
 *   sourceHeight: number,
 *   targetWidth?: number | null,
 *   targetHeight?: number | null,
 *   scaleFactor?: number | null,
 *   minFontPx?: number,
 *   box?: { left: number, top: number, width: number, height: number } | null,
 * }} params
 */
export function verifyScaledLabelLegibility({
  fontSizePx,
  sourceWidth,
  sourceHeight,
  targetWidth = null,
  targetHeight = null,
  scaleFactor = null,
  minFontPx = MIN_LEGIBLE_FONT_PX,
  box = null,
}) {
  let effectiveScale = 1;
  if (typeof scaleFactor === 'number' && Number.isFinite(scaleFactor) && scaleFactor > 0) {
    effectiveScale = scaleFactor;
  } else if (
    typeof targetWidth === 'number' &&
    typeof targetHeight === 'number' &&
    targetWidth > 0 &&
    targetHeight > 0
  ) {
    effectiveScale = Math.min(targetWidth / sourceWidth, targetHeight / sourceHeight);
  } else if (typeof targetWidth === 'number' && targetWidth > 0) {
    effectiveScale = targetWidth / sourceWidth;
  } else if (typeof targetHeight === 'number' && targetHeight > 0) {
    effectiveScale = targetHeight / sourceHeight;
  }

  const postScaleFontPx = Math.round(fontSizePx * effectiveScale * 100) / 100;
  const boundsWithinCanvas = box
    ? box.left >= 0 &&
      box.top >= 0 &&
      box.width > 0 &&
      box.height > 0 &&
      box.left + box.width <= sourceWidth &&
      box.top + box.height <= sourceHeight
    : true;

  const fontLegible = postScaleFontPx >= minFontPx;
  return {
    legible: fontLegible && boundsWithinCanvas,
    fontLegible,
    boundsWithinCanvas,
    fontSizePx,
    scaleFactor: effectiveScale,
    postScaleFontPx,
    minFontPx,
  };
}

function computeTopRightTagGeometry(width, height, label, options = {}) {
  const scaleFactorHint =
    typeof options.scaleFactor === 'number' && options.scaleFactor > 0
      ? options.scaleFactor
      : typeof options.targetWidth === 'number' && typeof options.targetHeight === 'number'
        ? Math.min(options.targetWidth / width, options.targetHeight / height)
        : typeof options.targetWidth === 'number'
          ? options.targetWidth / width
          : typeof options.targetHeight === 'number'
            ? options.targetHeight / height
            : 1;

  const baseFont =
    typeof options.fontSizePx === 'number' && options.fontSizePx > 0
      ? Math.round(options.fontSizePx)
      : Math.max(MIN_LEGIBLE_FONT_PX, Math.min(64, Math.round(height * 0.042)));

  const minFontPx = options.minFontPx ?? MIN_LEGIBLE_FONT_PX;
  const fontSizePx =
    options.autoScaleFont === true && scaleFactorHint < 1
      ? Math.min(Math.floor(height * 0.14), Math.max(baseFont, Math.ceil(minFontPx / scaleFactorHint)))
      : baseFont;

  const marginPx = Math.max(8, Math.round(Math.min(width, height) * 0.02));
  const padX = Math.ceil(fontSizePx * 0.6);
  const padY = Math.ceil(fontSizePx * 0.35);
  const maxBoxWidth = width - marginPx * 2;
  const estimatedTextWidth = Math.ceil(label.length * fontSizePx * 0.66);
  const boxWidth = Math.max(40, Math.min(maxBoxWidth, estimatedTextWidth + padX * 2));
  const boxHeight = Math.min(height - marginPx * 2, Math.ceil(fontSizePx * 1.35 + padY * 2));
  const left = width - marginPx - boxWidth;
  const top = marginPx;

  return {
    fontSizePx,
    marginPx,
    padX,
    padY,
    box: { left, top, width: boxWidth, height: boxHeight },
    textLength: Math.min(boxWidth - padX * 2, Math.ceil(label.length * fontSizePx * 0.62)),
  };
}

/**
 * Stamps a high-contrast top-right identity name tag onto a fresh DeliveryDerivative copy.
 * CleanOriginal bytes remain completely untouched. Verifies post-scale pixel legibility (>= 14px).
 *
 * @param {Buffer | Uint8Array} cleanOriginalBytes
 * @param {{
 *   label: string,
 *   entityId?: string | null,
 *   sourceRevision?: string | number | null,
 *   targetWidth?: number | null,
 *   targetHeight?: number | null,
 *   scaleFactor?: number | null,
 *   fontSizePx?: number | null,
 *   minFontPx?: number,
 *   autoScaleFont?: boolean,
 * }} options
 */
export async function stampIdentityLabel(cleanOriginalBytes, options = {}) {
  const inputBuf = toBuffer(cleanOriginalBytes);
  const cleanOriginalSha256 = sha256Hex(inputBuf);
  const label = sanitizeIdentityLabel(options.label);

  // S-03: normalize EXIF orientation 1..8 -> 1 BEFORE measuring width/height or compositing SVGs.
  const normalized = await normalizeOrientedCanvas(inputBuf);
  const { width, height } = normalized;

  if (width < MIN_CANVAS_WIDTH_PX || height < MIN_CANVAS_HEIGHT_PX) {
    throw makeError(
      'image_too_small_for_label',
      `Image canvas ${width}x${height} is below minimum ${MIN_CANVAS_WIDTH_PX}x${MIN_CANVAS_HEIGHT_PX}`,
      400,
    );
  }

  const geom = computeTopRightTagGeometry(width, height, label, options);
  const legibility = verifyScaledLabelLegibility({
    fontSizePx: geom.fontSizePx,
    sourceWidth: width,
    sourceHeight: height,
    targetWidth: options.targetWidth ?? null,
    targetHeight: options.targetHeight ?? null,
    scaleFactor: options.scaleFactor ?? null,
    minFontPx: options.minFontPx ?? MIN_LEGIBLE_FONT_PX,
    box: geom.box,
  });

  if (!legibility.fontLegible) {
    throw makeError(
      'stapled_label_below_legibility_floor',
      `Post-scale top-right label height ${legibility.postScaleFontPx}px is below ${legibility.minFontPx}px minimum`,
      422,
      legibility,
    );
  }
  if (!legibility.boundsWithinCanvas) {
    throw makeError(
      'stapled_label_out_of_bounds',
      `Top-right label box escapes EXIF-1 normalized canvas (${width}x${height})`,
      500,
      { width, height, box: geom.box },
    );
  }

  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${geom.box.width}" height="${geom.box.height}">` +
      `<rect width="100%" height="100%" rx="4" ry="4" fill="#000000" fill-opacity="0.88"/>` +
      `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${geom.fontSizePx}" font-weight="bold" fill="#ffffff" ` +
      `textLength="${geom.textLength}" lengthAdjust="spacingAndGlyphs">${escapeXml(label)}</text>` +
      `</svg>`,
  );

  const outputBytes = await sharp(normalized.bytes, { failOn: 'error' })
    .composite([{ input: svg, left: geom.box.left, top: geom.box.top }])
    .withMetadata({ orientation: CANONICAL_EXIF_ORIENTATION })
    .png()
    .toBuffer();

  const outMeta = await sharp(outputBytes, { failOn: 'error' }).metadata();
  const derivativeSha256 = sha256Hex(outputBytes);
  const transformSpec = {
    normalizedExifOrientation: CANONICAL_EXIF_ORIENTATION,
    sourceOrientation: normalized.originalOrientation,
    placement: 'top_right',
    marginPx: geom.marginPx,
    box: geom.box,
    fontSizePx: geom.fontSizePx,
    scaleFactor: legibility.scaleFactor,
    postScaleFontPx: legibility.postScaleFontPx,
    minLegibleFontPx: legibility.minFontPx,
    legible: true,
  };

  return {
    assetRole: 'DeliveryDerivative',
    staplingPolicy: 'top_right_label',
    bytes: outputBytes,
    mimeType: 'image/png',
    width: outMeta.width,
    height: outMeta.height,
    orientation: outMeta.orientation ?? CANONICAL_EXIF_ORIENTATION,
    originalOrientation: normalized.originalOrientation,
    label,
    entityId: options.entityId ?? null,
    sourceRevision: options.sourceRevision ?? null,
    cleanOriginalSha256,
    normalizedCleanSha256: normalized.sha256,
    derivativeSha256,
    fontVersion: FONT_VERSION,
    transformSpec,
    derivativeKey: sha256Hex(
      Buffer.from(
        [
          cleanOriginalSha256,
          options.entityId ?? '',
          options.sourceRevision ?? '',
          label,
          'top_right_label',
          FONT_VERSION,
        ].join('|'),
      ),
    ),
  };
}

/**
 * Stamps the center diagonal yellow `STYLE REFERENCE - DO NOT USE` banner strictly onto a
 * fresh DeliveryDerivative copy after normalizing the canvas to EXIF orientation 1.
 *
 * @param {Buffer | Uint8Array} cleanOriginalBytes
 * @param {{
 *   bannerText?: string,
 *   angleDeg?: number,
 *   minFontPx?: number,
 * }} options
 */
export async function stampStyleExclusionBanner(cleanOriginalBytes, options = {}) {
  const inputBuf = toBuffer(cleanOriginalBytes);
  const cleanOriginalSha256 = sha256Hex(inputBuf);
  const bannerText = sanitizeIdentityLabel(options.bannerText ?? DEFAULT_STYLE_BANNER_TEXT);

  const normalized = await normalizeOrientedCanvas(inputBuf);
  const { width, height } = normalized;

  if (width < MIN_CANVAS_WIDTH_PX || height < MIN_CANVAS_HEIGHT_PX) {
    throw makeError(
      'image_too_small_for_label',
      `Image canvas ${width}x${height} is below minimum ${MIN_CANVAS_WIDTH_PX}x${MIN_CANVAS_HEIGHT_PX}`,
      400,
    );
  }

  const angleDeg = typeof options.angleDeg === 'number' ? options.angleDeg : -24;
  const includeSubtext = options.includeSubtext !== false;
  const subtext = includeSubtext ? String(options.subtext ?? STYLE_BANNER_SUBTEXT).trim() : '';
  const bandHeightPx = Math.max(includeSubtext ? 38 : 28, Math.round(Math.min(width, height) * (includeSubtext ? 0.14 : 0.12)));
  const fontSizePx = Math.max(MIN_LEGIBLE_FONT_PX, Math.round(bandHeightPx * (includeSubtext ? 0.38 : 0.5)));
  const subFontSizePx = Math.max(10, Math.round(fontSizePx * 0.48));
  const minFontPx = options.minFontPx ?? MIN_LEGIBLE_FONT_PX;
  if (fontSizePx < minFontPx) {
    throw makeError(
      'stapled_label_below_legibility_floor',
      `Banner font height ${fontSizePx}px is below ${minFontPx}px minimum`,
      422,
    );
  }

  const spanWidth = Math.ceil(Math.hypot(width, height) * 1.4);
  const maxTextLength = Math.floor(width * 0.88);
  const estTextLength = Math.ceil(bannerText.length * fontSizePx * 0.6);
  const textLenAttr =
    estTextLength > maxTextLength
      ? ` textLength="${maxTextLength}" lengthAdjust="spacingAndGlyphs"`
      : '';

  const mainY = subtext ? Math.round(height / 2 - bandHeightPx * 0.16) : height / 2;
  const subY = Math.round(height / 2 + bandHeightPx * 0.24);
  const estSubLength = Math.ceil(subtext.length * subFontSizePx * 0.52);
  const subLenAttr =
    estSubLength > maxTextLength
      ? ` textLength="${maxTextLength}" lengthAdjust="spacingAndGlyphs"`
      : '';
  const subtextSvg = subtext
    ? `<text x="${width / 2}" y="${subY}" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${subFontSizePx}" font-weight="normal" fill="#000000"${subLenAttr}>` +
      `${escapeXml(subtext)}</text>`
    : '';

  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
      `<g transform="rotate(${angleDeg} ${width / 2} ${height / 2})">` +
      `<rect x="${Math.round((width - spanWidth) / 2)}" y="${Math.round(height / 2 - bandHeightPx / 2)}" ` +
      `width="${spanWidth}" height="${bandHeightPx}" fill="#ffd400"/>` +
      `<text x="${width / 2}" y="${mainY}" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${fontSizePx}" font-weight="bold" fill="#000000"${textLenAttr}>` +
      `${escapeXml(bannerText)}</text>` +
      subtextSvg +
      `</g></svg>`,
  );

  const outputBytes = await sharp(normalized.bytes, { failOn: 'error' })
    .composite([{ input: svg, left: 0, top: 0 }])
    .withMetadata({ orientation: CANONICAL_EXIF_ORIENTATION })
    .png()
    .toBuffer();

  const outMeta = await sharp(outputBytes, { failOn: 'error' }).metadata();
  const derivativeSha256 = sha256Hex(outputBytes);

  return {
    assetRole: 'DeliveryDerivative',
    staplingPolicy: 'center_yellow_style_exclusion',
    bytes: outputBytes,
    mimeType: 'image/png',
    width: outMeta.width,
    height: outMeta.height,
    orientation: outMeta.orientation ?? CANONICAL_EXIF_ORIENTATION,
    originalOrientation: normalized.originalOrientation,
    bannerText,
    ...(subtext ? { subtext } : {}),
    cleanOriginalSha256,
    normalizedCleanSha256: normalized.sha256,
    derivativeSha256,
    fontVersion: FONT_VERSION,
    transformSpec: {
      normalizedExifOrientation: CANONICAL_EXIF_ORIENTATION,
      sourceOrientation: normalized.originalOrientation,
      placement: 'center_diagonal_yellow',
      angleDeg,
      bandHeightPx,
      fontSizePx,
      bandColor: '#ffd400',
      textColor: '#000000',
    },
    derivativeKey: sha256Hex(
      Buffer.from([cleanOriginalSha256, bannerText, 'center_yellow_style_exclusion', FONT_VERSION].join('|')),
    ),
  };
}

/**
 * Stamps a non-identity guide banner (e.g., `previs_banner`, `blocking_still`, or `continuity_banner`)
 * onto a fresh DeliveryDerivative copy after EXIF-1 normalization.
 */
async function stampGuideBanner(
  cleanOriginalBytes,
  { staplingPolicy, bannerText, bandColor = '#1f2937', textColor = '#f9fafb', fillOpacity = 0.92 },
) {
  const inputBuf = toBuffer(cleanOriginalBytes);
  const cleanOriginalSha256 = sha256Hex(inputBuf);
  const text = sanitizeIdentityLabel(bannerText);
  const normalized = await normalizeOrientedCanvas(inputBuf);
  const { width, height } = normalized;

  if (width < MIN_CANVAS_WIDTH_PX || height < MIN_CANVAS_HEIGHT_PX) {
    throw makeError(
      'image_too_small_for_label',
      `Image canvas ${width}x${height} is below minimum ${MIN_CANVAS_WIDTH_PX}x${MIN_CANVAS_HEIGHT_PX}`,
      400,
    );
  }

  const fontSizePx = Math.max(MIN_LEGIBLE_FONT_PX, Math.min(34, Math.round(height * 0.032)));
  const bandHeightPx = Math.max(30, Math.ceil(fontSizePx * 1.8));
  const maxTextLength = Math.floor(width * 0.94);
  const estTextLength = Math.ceil(text.length * fontSizePx * 0.6);
  const textLenAttr =
    estTextLength > maxTextLength
      ? ` textLength="${maxTextLength}" lengthAdjust="spacingAndGlyphs"`
      : '';

  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${bandHeightPx}">` +
      `<rect width="100%" height="100%" fill="${bandColor}" fill-opacity="${fillOpacity}"/>` +
      `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${fontSizePx}" font-weight="bold" fill="${textColor}"${textLenAttr}>${escapeXml(text)}</text>` +
      `</svg>`,
  );

  const outputBytes = await sharp(normalized.bytes, { failOn: 'error' })
    .composite([{ input: svg, left: 0, top: 0 }])
    .withMetadata({ orientation: CANONICAL_EXIF_ORIENTATION })
    .png()
    .toBuffer();

  const outMeta = await sharp(outputBytes, { failOn: 'error' }).metadata();
  return {
    assetRole: 'DeliveryDerivative',
    staplingPolicy,
    bytes: outputBytes,
    mimeType: 'image/png',
    width: outMeta.width,
    height: outMeta.height,
    orientation: outMeta.orientation ?? CANONICAL_EXIF_ORIENTATION,
    originalOrientation: normalized.originalOrientation,
    bannerText: text,
    cleanOriginalSha256,
    normalizedCleanSha256: normalized.sha256,
    derivativeSha256: sha256Hex(outputBytes),
    fontVersion: FONT_VERSION,
    transformSpec: {
      normalizedExifOrientation: CANONICAL_EXIF_ORIENTATION,
      sourceOrientation: normalized.originalOrientation,
      placement: 'top_banner',
      bandHeightPx,
      fontSizePx,
      bandColor,
      textColor,
    },
    derivativeKey: sha256Hex(Buffer.from([cleanOriginalSha256, text, staplingPolicy, bandColor, FONT_VERSION].join('|'))),
  };
}

/**
 * Creates a fresh `DeliveryDerivative` from immutable `CleanOriginal` bytes according to `staplingPolicy`.
 *
 * @param {{
 *   cleanOriginalBytes: Buffer | Uint8Array,
 *   staplingPolicy: 'top_right_label' | 'center_yellow_style_exclusion' | 'previs_banner' | 'blocking_still' | 'continuity_banner' | 'clean',
 *   label?: string,
 *   entityId?: string | null,
 *   sourceRevision?: string | number | null,
 *   bannerText?: string,
 *   bannerKind?: 'blocking_still' | 'previs_video',
 *   role?: string,
 *   targetWidth?: number | null,
 *   targetHeight?: number | null,
 *   scaleFactor?: number | null,
 *   minFontPx?: number,
 * }} params
 */
export async function createDeliveryDerivative(params) {
  const { cleanOriginalBytes, staplingPolicy } = params || {};
  if (!cleanOriginalBytes) {
    throw makeError('clean_original_required', 'cleanOriginalBytes is required', 400);
  }
  switch (staplingPolicy) {
    case 'top_right_label':
      return stampIdentityLabel(cleanOriginalBytes, params);
    case 'center_yellow_style_exclusion':
      return stampStyleExclusionBanner(cleanOriginalBytes, params);
    case 'previs_banner': {
      const isPrevisVideo = params.bannerKind === 'previs_video' || params.role === 'previs_video';
      return stampGuideBanner(cleanOriginalBytes, {
        staplingPolicy: 'previs_banner',
        bannerText:
          params.bannerText ||
          (isPrevisVideo ? PREVIS_VIDEO_BANNER_TEXT : BLOCKING_STILL_BANNER_TEXT),
        bandColor: params.bandColor || '#111827',
        textColor: params.textColor || '#f9fafb',
      });
    }
    case 'blocking_still':
      return stampGuideBanner(cleanOriginalBytes, {
        staplingPolicy: 'previs_banner',
        bannerText: params.bannerText || BLOCKING_STILL_BANNER_TEXT,
        bandColor: params.bandColor || '#111827',
        textColor: params.textColor || '#f9fafb',
      });
    case 'continuity_banner':
      return stampGuideBanner(cleanOriginalBytes, {
        staplingPolicy: 'continuity_banner',
        bannerText: params.bannerText || CONTINUITY_BANNER_TEXT,
        bandColor: '#ffd400',
        textColor: '#000000',
        fillOpacity: 1,
      });
    case 'clean': {
      const inputBuf = toBuffer(cleanOriginalBytes);
      const cleanOriginalSha256 = sha256Hex(inputBuf);
      const normalized = await normalizeOrientedCanvas(inputBuf);
      return {
        assetRole: 'DeliveryDerivative',
        staplingPolicy: 'clean',
        bytes: normalized.bytes,
        mimeType: normalized.mimeType,
        width: normalized.width,
        height: normalized.height,
        orientation: normalized.orientation,
        originalOrientation: normalized.originalOrientation,
        cleanOriginalSha256,
        normalizedCleanSha256: normalized.sha256,
        derivativeSha256: normalized.sha256,
        fontVersion: FONT_VERSION,
        transformSpec: {
          normalizedExifOrientation: CANONICAL_EXIF_ORIENTATION,
          sourceOrientation: normalized.originalOrientation,
          placement: 'none',
        },
        derivativeKey: sha256Hex(Buffer.from([cleanOriginalSha256, 'clean', FONT_VERSION].join('|'))),
      };
    }
    default:
      throw makeError('unsupported_stapling_policy', `Unsupported staplingPolicy "${staplingPolicy}"`, 400);
  }
}

/**
 * D9: Entity renames NEVER touch or regenerate CleanOriginal bytes; they re-stamp
 * fresh DeliveryDerivative copies from the immutable CleanOriginal bytes.
 *
 * @param {{
 *   cleanOriginalBytes: Buffer | Uint8Array,
 *   expectedCleanOriginalSha256?: string | null,
 *   entityId: string,
 *   previousLabel: string,
 *   newLabel: string,
 *   sourceRevision?: string | number | null,
 *   assetStore?: { putObject: Function } | null,
 *   bucket?: string,
 *   derivativeObjectPath?: string,
 *   isShadowMode?: boolean,
 *   targetWidth?: number | null,
 *   targetHeight?: number | null,
 *   scaleFactor?: number | null,
 * }} params
 */
export async function restampOnEntityRename(params) {
  const {
    cleanOriginalBytes,
    expectedCleanOriginalSha256 = null,
    entityId,
    previousLabel,
    newLabel,
    sourceRevision = null,
    assetStore = null,
    bucket = 'morpheus-assets',
    derivativeObjectPath = null,
    isShadowMode = false,
    targetWidth = null,
    targetHeight = null,
    scaleFactor = null,
  } = params || {};

  const inputBuf = toBuffer(cleanOriginalBytes);
  const actualCleanSha = sha256Hex(inputBuf);
  if (expectedCleanOriginalSha256 && actualCleanSha !== expectedCleanOriginalSha256) {
    throw makeError(
      'clean_original_sha256_mismatch',
      `CleanOriginal SHA-256 mismatch during entity rename: expected ${expectedCleanOriginalSha256}, got ${actualCleanSha}`,
      409,
    );
  }

  const derivative = await stampIdentityLabel(inputBuf, {
    label: newLabel,
    entityId,
    sourceRevision,
    targetWidth,
    targetHeight,
    scaleFactor,
  });

  let storedObject = null;
  if (assetStore && derivativeObjectPath) {
    storedObject = await assetStore.putObject({
      bucket,
      objectPath: derivativeObjectPath,
      bytes: derivative.bytes,
      mimeType: derivative.mimeType,
      assetRole: 'DeliveryDerivative',
      expectedSha256: derivative.derivativeSha256,
      isShadowMode,
    });
  }

  return {
    entityId,
    previousLabel: sanitizeIdentityLabel(previousLabel),
    newLabel: derivative.label,
    cleanOriginalSha256: actualCleanSha,
    cleanOriginalUntouched: true,
    derivative,
    storedObject,
  };
}

function runCommandAsync(command, args) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });
    child.on('error', (err) => reject(err));
    child.on('close', (code) => {
      if (code === 0) resolve({ stdout, stderr });
      else reject(new Error(`${command} exited with code ${code}: ${stderr.slice(0, 600)}`));
    });
  });
}

async function probeVideoMeta(videoPath, ffprobePath = 'ffprobe') {
  const { stdout } = await runCommandAsync(ffprobePath, [
    '-v',
    'error',
    '-print_format',
    'json',
    '-show_streams',
    '-show_format',
    videoPath,
  ]);
  const parsed = JSON.parse(stdout || '{}');
  const videoStream = (parsed.streams || []).find((s) => s.codec_type === 'video');
  if (!videoStream || !videoStream.width || !videoStream.height) {
    throw makeError('invalid_previs_video', `No valid video stream found in ${videoPath}`, 400);
  }
  const durationSeconds = Number(parsed.format?.duration ?? videoStream.duration ?? 0);
  return {
    width: Number(videoStream.width),
    height: Number(videoStream.height),
    durationSeconds: Number.isFinite(durationSeconds) ? Math.round(durationSeconds * 1000) / 1000 : 0,
    codec: videoStream.codec_name || null,
    streams: parsed.streams || [],
  };
}

/**
 * Stamps the exact verbatim previs banner across the very top of a previs MP4 file
 * (`"REPRESENTATIVE MOTION BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE"`)
 * using sharp + local ffmpeg overlay, returning a fresh DeliveryDerivative MP4 without
 * mutating the CleanOriginal input.
 *
 * @param {Buffer | Uint8Array | { bytes?: Buffer | Uint8Array, inputPath?: string }} inputVideo
 * @param {{
 *   inputPath?: string,
 *   outputPath?: string,
 *   bannerText?: string,
 *   bandColor?: string,
 *   textColor?: string,
 *   ffmpegPath?: string,
 *   ffprobePath?: string,
 * }} [options]
 */
export async function stampPrevisVideoBanner(inputVideo, options = {}) {
  const opts = typeof inputVideo === 'object' && inputVideo !== null && !Buffer.isBuffer(inputVideo) && !(inputVideo instanceof Uint8Array)
    ? { ...inputVideo, ...options }
    : { ...options, bytes: inputVideo };

  const bannerText = sanitizeIdentityLabel(opts.bannerText ?? PREVIS_VIDEO_BANNER_TEXT);
  const ffmpegPath = opts.ffmpegPath || 'ffmpeg';
  const ffprobePath = opts.ffprobePath || 'ffprobe';
  const bandColor = opts.bandColor || '#111827';
  const textColor = opts.textColor || '#ffffff';

  if (!opts.inputPath && !opts.bytes) {
    throw makeError('previs_video_required', 'inputVideo bytes or inputPath is required', 400);
  }

  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-previs-stamp-'));
  try {
    let sourcePath = opts.inputPath;
    let cleanBytes;
    if (opts.bytes) {
      cleanBytes = toBuffer(opts.bytes);
      sourcePath = path.join(tmpDir, 'clean-input.mp4');
      await fs.writeFile(sourcePath, cleanBytes);
    } else {
      cleanBytes = await fs.readFile(sourcePath);
    }
    const cleanOriginalSha256 = sha256Hex(cleanBytes);

    const meta = await probeVideoMeta(sourcePath, ffprobePath);
    const { width, height } = meta;
    const fontSizePx = Math.max(MIN_LEGIBLE_FONT_PX, Math.min(28, Math.round(height * 0.034)));
    const bandHeightPx = Math.max(30, Math.ceil(fontSizePx * 1.8));
    // Ensure even height for crisp overlay
    const evenBandHeight = bandHeightPx % 2 === 0 ? bandHeightPx : bandHeightPx + 1;
    const maxTextLength = Math.floor(width * 0.94);
    const estTextLength = Math.ceil(bannerText.length * fontSizePx * 0.6);
    const textLenAttr =
      estTextLength > maxTextLength
        ? ` textLength="${maxTextLength}" lengthAdjust="spacingAndGlyphs"`
        : '';

    const bannerSvg = Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${evenBandHeight}">` +
        `<rect width="100%" height="100%" fill="${bandColor}" fill-opacity="0.92"/>` +
        `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" ` +
        `font-family="Arial,DejaVu Sans,sans-serif" font-size="${fontSizePx}" font-weight="bold" fill="${textColor}"${textLenAttr}>${escapeXml(bannerText)}</text>` +
        `</svg>`,
    );
    const bannerPngPath = path.join(tmpDir, 'previs-banner.png');
    await sharp(bannerSvg).png().toFile(bannerPngPath);

    const targetOutPath = opts.outputPath || path.join(tmpDir, 'previs-stamped.mp4');
    await runCommandAsync(ffmpegPath, [
      '-y',
      '-i',
      sourcePath,
      '-i',
      bannerPngPath,
      '-filter_complex',
      '[0:v][1:v]overlay=0:0:format=auto[v]',
      '-map',
      '[v]',
      '-map',
      '0:a?',
      '-c:v',
      'libx264',
      '-pix_fmt',
      'yuv420p',
      '-preset',
      'veryfast',
      '-crf',
      '20',
      '-c:a',
      'copy',
      '-movflags',
      '+faststart',
      targetOutPath,
    ]);

    const stampedBytes = await fs.readFile(targetOutPath);
    const outMeta = await probeVideoMeta(targetOutPath, ffprobePath);
    return {
      assetRole: 'DeliveryDerivative',
      staplingPolicy: 'previs_video_banner',
      mimeType: 'video/mp4',
      bannerText,
      bytes: stampedBytes,
      outputPath: opts.outputPath ? targetOutPath : null,
      width: outMeta.width,
      height: outMeta.height,
      durationSeconds: outMeta.durationSeconds,
      cleanOriginalSha256,
      derivativeSha256: sha256Hex(stampedBytes),
      transformSpec: {
        placement: 'top_banner',
        bandHeightPx: evenBandHeight,
        fontSizePx,
        bandColor,
        textColor,
      },
    };
  } finally {
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
}

function assertCleanStyleTexts(values = [], label) {
  for (const val of values) {
    const text = String(val ?? '').trim();
    if (!text) continue;
    const clean = validatePromptTextClean(text);
    if (!clean.valid) {
      throw makeError(clean.violations[0].code, `${label}: ${clean.violations[0].detail}`, 422, clean.violations);
    }
    if (STYLE_SHEET_STORY_LEAK_RE.test(text)) {
      throw makeError(
        'style_sheet_story_leak',
        `${label} must not reference story characters, beats, dialogue, or time points ("${text}")`,
        422,
      );
    }
  }
}

/**
 * Builds and validates the fixed Style Sheet 8-cell collage grid preset matching
 * `lucid-house-v2-agent (2).md` (Environments x Lighting, `@image1` anchor, zero story text,
 * and corner-to-corner yellow `STYLE REFERENCE - DO NOT USE` tag metadata).
 *
 * @param {{
 *   name?: string,
 *   medium?: 'film_cut' | 'trailer' | 'music_video' | 'storyboard' | 'comic_book',
 *   source?: 'upload' | 'generated',
 *   visualStyle?: string,
 *   anchorImage?: { assetId?: string, url?: string, cleanOriginalSha256?: string } | null,
 *   notes?: string[],
 *   exclusions?: string[],
 *   pairingOffset?: number,
 * }} [options]
 */
export function buildStyleSheetPreset(options = {}) {
  const {
    name,
    medium = 'film_cut',
    source = 'generated',
    visualStyle = '',
    anchorImage = null,
    notes = [],
    exclusions = [],
    pairingOffset = 0,
  } = options || {};

  const allowedMediums = new Set(['film_cut', 'trailer', 'music_video', 'storyboard', 'comic_book']);
  if (!allowedMediums.has(medium)) {
    throw makeError('unsupported_medium', `Unsupported medium "${medium}" for style_sheet preset`, 400);
  }
  if (!['upload', 'generated'].includes(source)) {
    throw makeError('invalid_style_source', `Style sheet source must be "upload" or "generated", got "${source}"`, 400);
  }

  const cleanNotes = Array.from(new Set((notes || []).map((s) => String(s ?? '').trim()).filter(Boolean)));
  const cleanExclusions = Array.from(new Set((exclusions || []).map((s) => String(s ?? '').trim()).filter(Boolean)));
  assertCleanStyleTexts([visualStyle, ...cleanNotes, ...cleanExclusions], 'style_sheet');

  const offset = Number.isInteger(pairingOffset) ? ((pairingOffset % 8) + 8) % 8 : 0;
  const gridCells = STYLE_SHEET_ENVIRONMENTS.map((environment, idx) => ({
    cellIndex: idx + 1,
    environment,
    lighting: STYLE_SHEET_LIGHTING[(idx + offset) % STYLE_SHEET_LIGHTING.length],
  }));

  const promptParts = [...STYLE_SHEET_PRESET_LINES];
  if (source === 'generated' && visualStyle.trim()) {
    promptParts.push(`Anchor style direction: ${visualStyle.trim()}.`);
  }
  if (cleanNotes.length > 0) {
    promptParts.push(`Notes: ${cleanNotes.join('; ')}.`);
  }
  if (cleanExclusions.length > 0) {
    promptParts.push(`without ${cleanExclusions.join(', without ')}`);
  }

  return {
    card: 'style_sheet',
    name: name || `${medium}_style_sheet`,
    medium,
    source,
    presetKey: 'engine.style_sheet_preset',
    orderedInputs: [
      {
        slotOrdinal: 'Image1',
        role: 'anchor_image',
        assetId: anchorImage?.assetId ?? null,
        url: anchorImage?.url ?? null,
        cleanOriginalSha256: anchorImage?.cleanOriginalSha256 ?? null,
      },
    ],
    environments: [...STYLE_SHEET_ENVIRONMENTS],
    lighting: [...STYLE_SHEET_LIGHTING],
    gridCells,
    presetPromptLines: [...STYLE_SHEET_PRESET_LINES],
    compiledPromptText: promptParts.join('\n'),
    notes: cleanNotes,
    exclusions: cleanExclusions,
    tag: {
      text: DEFAULT_STYLE_BANNER_TEXT,
      subtext: STYLE_BANNER_SUBTEXT,
      placement: 'diagonal_corner_to_corner',
      colors: {
        bar: '#ffd400',
        text: '#000000',
      },
    },
  };
}

/**
 * Builds and validates an Actor-Free Location Reference preset matching
 * `lucid-house-v2-agent (2).md`:
 * `@image1` = actor-free 3D capture grid, `@image2` = location identity, `@image3` = style sheet (LAST).
 * Hard-blocks if any human figure / actor / stand-in is present in `anchorGrid`.
 *
 * @param {{
 *   name?: string,
 *   owner: string,
 *   ownerLabel?: string,
 *   identity: string,
 *   shots?: string[],
 *   anchorGrid: {
 *     assetId: string,
 *     url?: string,
 *     cleanOriginalSha256?: string,
 *     actorFree?: boolean,
 *     actorsPresent?: boolean,
 *     actorCount?: number,
 *     standInsPresent?: boolean,
 *     detectedActors?: unknown[],
 *     viewpoints?: string[],
 *   },
 *   identityImage: { assetId: string, url?: string, cleanOriginalSha256?: string },
 *   styleSheet: { assetId: string, url?: string, cleanOriginalSha256?: string, derivativeSha256?: string },
 *   notes?: string[],
 *   exclusions?: string[],
 * }} options
 */
export function buildLocationPreset(options = {}) {
  const {
    name,
    owner,
    ownerLabel,
    identity,
    shots = [],
    anchorGrid,
    identityImage,
    styleSheet,
    notes = [],
    exclusions = [],
  } = options || {};

  if (!owner || !identity) {
    throw makeError('missing_location_owner_or_identity', 'owner and identity are required for location_reference preset', 400);
  }
  if (!anchorGrid || typeof anchorGrid !== 'object' || !anchorGrid.assetId) {
    throw makeError(
      'missing_location_anchor_grid',
      'Actor-free 3D anchorGrid with assetId is required for location_reference preset',
      422,
    );
  }

  const hasActors =
    anchorGrid.actorFree === false ||
    anchorGrid.actorsPresent === true ||
    anchorGrid.standInsPresent === true ||
    Number(anchorGrid.actorCount ?? 0) > 0 ||
    Number(anchorGrid.actorCountRendered ?? 0) > 0 ||
    (Array.isArray(anchorGrid.detectedActors) && anchorGrid.detectedActors.length > 0);

  if (hasActors) {
    throw makeError(
      'location_grid_not_actor_free',
      'Location Reference anchor_grid MUST be actor-free (zero human figures, characters, or proxy stand-ins allowed).',
      422,
      {
        owner,
        anchorGridAssetId: anchorGrid.assetId,
        remediation:
          'Hide all character/creature stand-ins and temporary props in SpatialLang before capturing the Location anchor grid (@image1).',
      },
    );
  }

  if (!identityImage || !identityImage.assetId) {
    throw makeError('missing_location_identity_image', 'Approved identityImage (@image2) is required', 422);
  }
  if (!styleSheet || !styleSheet.assetId) {
    throw makeError('missing_style_sheet', 'Approved tagged styleSheet (@image3, always last) is required', 422);
  }

  const cleanNotes = Array.from(new Set((notes || []).map((s) => String(s ?? '').trim()).filter(Boolean)));
  const cleanExclusions = Array.from(
    new Set(
      ['any people, human figures, actors, or mannequins', ...(exclusions || [])]
        .map((s) => String(s ?? '').trim())
        .filter(Boolean),
    ),
  );

  const label = sanitizeIdentityLabel(ownerLabel || String(owner).replace(/^@/, ''));
  const promptParts = [LOCATION_REFERENCE_PRESET_PROMPT];
  if (cleanNotes.length > 0) {
    promptParts.push(`Notes: ${cleanNotes.join('; ')}.`);
  }
  promptParts.push(`without ${cleanExclusions.join(', without ')}`);

  const compiledPromptText = promptParts.join('\n');
  const cleanCheck = validatePromptTextClean(compiledPromptText);
  if (!cleanCheck.valid) {
    throw makeError(cleanCheck.violations[0].code, cleanCheck.violations[0].detail, 422, cleanCheck.violations);
  }

  return {
    card: 'location_reference',
    name: name || `${String(owner).replace(/^@/, '')}_ref`,
    owner,
    identity,
    shots: [...shots],
    actorFreeVerified: true,
    orderedInputs: [
      {
        slotOrdinal: 'Image1',
        role: 'anchor_grid',
        actorFree: true,
        assetId: anchorGrid.assetId,
        url: anchorGrid.url ?? null,
        cleanOriginalSha256: anchorGrid.cleanOriginalSha256 ?? null,
      },
      {
        slotOrdinal: 'Image2',
        role: 'identity_image',
        assetId: identityImage.assetId,
        url: identityImage.url ?? null,
        cleanOriginalSha256: identityImage.cleanOriginalSha256 ?? null,
      },
      {
        slotOrdinal: 'Image3',
        role: 'style_sheet',
        assetId: styleSheet.assetId,
        url: styleSheet.url ?? null,
        cleanOriginalSha256: styleSheet.cleanOriginalSha256 ?? null,
        derivativeSha256: styleSheet.derivativeSha256 ?? null,
      },
    ],
    presetPrompt: LOCATION_REFERENCE_PRESET_PROMPT,
    compiledPromptText,
    notes: cleanNotes,
    exclusions: cleanExclusions,
    tag: {
      placement: 'top_right',
      label,
    },
  };
}
