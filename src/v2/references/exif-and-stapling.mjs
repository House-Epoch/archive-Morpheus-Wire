import crypto from 'node:crypto';
import sharp from 'sharp';

export const CANONICAL_EXIF_ORIENTATION = 1;
export const DEFAULT_STYLE_BANNER_TEXT = 'STYLE REFERENCE - DO NOT USE';
export const MIN_LEGIBLE_FONT_PX = 14;
export const MIN_CANVAS_WIDTH_PX = 160;
export const MIN_CANVAS_HEIGHT_PX = 120;
export const FONT_VERSION = 'sans-bold-v2';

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
  const bandHeightPx = Math.max(28, Math.round(Math.min(width, height) * 0.12));
  const fontSizePx = Math.max(MIN_LEGIBLE_FONT_PX, Math.round(bandHeightPx * 0.5));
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

  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
      `<g transform="rotate(${angleDeg} ${width / 2} ${height / 2})">` +
      `<rect x="${Math.round((width - spanWidth) / 2)}" y="${Math.round(height / 2 - bandHeightPx / 2)}" ` +
      `width="${spanWidth}" height="${bandHeightPx}" fill="#ffd400"/>` +
      `<text x="${width / 2}" y="${height / 2}" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${fontSizePx}" font-weight="bold" fill="#000000"${textLenAttr}>` +
      `${escapeXml(bannerText)}</text>` +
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
 * Stamps a non-identity guide banner (e.g., `previs_banner` or `continuity_banner`)
 * onto a fresh DeliveryDerivative copy after EXIF-1 normalization.
 */
async function stampGuideBanner(cleanOriginalBytes, { staplingPolicy, bannerText, bandColor = '#1f2937', textColor = '#f9fafb' }) {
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

  const fontSizePx = Math.max(MIN_LEGIBLE_FONT_PX, Math.min(36, Math.round(height * 0.032)));
  const bandHeightPx = Math.ceil(fontSizePx * 1.7);
  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${bandHeightPx}">` +
      `<rect width="100%" height="100%" fill="${bandColor}" fill-opacity="0.88"/>` +
      `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" ` +
      `font-family="Arial,DejaVu Sans,sans-serif" font-size="${fontSizePx}" font-weight="bold" fill="${textColor}">${escapeXml(text)}</text>` +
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
    },
    derivativeKey: sha256Hex(Buffer.from([cleanOriginalSha256, text, staplingPolicy, FONT_VERSION].join('|'))),
  };
}

/**
 * Creates a fresh `DeliveryDerivative` from immutable `CleanOriginal` bytes according to `staplingPolicy`.
 *
 * @param {{
 *   cleanOriginalBytes: Buffer | Uint8Array,
 *   staplingPolicy: 'top_right_label' | 'center_yellow_style_exclusion' | 'previs_banner' | 'continuity_banner' | 'clean',
 *   label?: string,
 *   entityId?: string | null,
 *   sourceRevision?: string | number | null,
 *   bannerText?: string,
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
    case 'previs_banner':
      return stampGuideBanner(cleanOriginalBytes, {
        staplingPolicy,
        bannerText: params.bannerText || 'BLOCKING GUIDE ONLY',
      });
    case 'continuity_banner':
      return stampGuideBanner(cleanOriginalBytes, {
        staplingPolicy,
        bannerText: params.bannerText || 'PREVIOUS SHOT CONTINUITY',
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
