import crypto from 'node:crypto';
import sharp from 'sharp';
import {
  buildPerceivableReceipt,
  validateContract,
} from '@morpheus/contracts';

export const COMIC_DEFECT_TYPES = Object.freeze([
  'missing_text',
  'garbled_text',
  'wrong_font',
  'low_contrast',
  'edited_dialogue',
]);

export const DEFAULT_COMIC_FONT_FAMILY = 'Arial';
export const MIN_CONTRAST_RATIO = 4.5;
export const MIN_READABLE_FONT_PX = 10;

function makeError(code, message, status = 400, extra = {}) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  Object.assign(err, extra);
  return err;
}

function sha256Hex(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

function escapeXml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

export function parseHexColor(hex) {
  const clean = String(hex || '').trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{6}$/.test(clean)) {
    return {
      r: parseInt(clean.slice(0, 2), 16),
      g: parseInt(clean.slice(2, 4), 16),
      b: parseInt(clean.slice(4, 6), 16),
    };
  }
  if (/^[0-9a-fA-F]{3}$/.test(clean)) {
    return {
      r: parseInt(clean[0] + clean[0], 16),
      g: parseInt(clean[1] + clean[1], 16),
      b: parseInt(clean[2] + clean[2], 16),
    };
  }
  return null;
}

export function rgbToHex({ r, g, b }) {
  const to2 = (n) => clamp(Math.round(n), 0, 255).toString(16).padStart(2, '0');
  return `#${to2(r)}${to2(g)}${to2(b)}`;
}

export function relativeLuminance({ r, g, b }) {
  const srgb = [r, g, b].map((c) => {
    const v = clamp(c, 0, 255) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2];
}

export function contrastRatio(fgHex, bgHex) {
  const fg = parseHexColor(fgHex);
  const bg = parseHexColor(bgHex);
  if (!fg || !bg) return 1;
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return Number(((lighter + 0.05) / (darker + 0.05)).toFixed(2));
}

export function pickHighContrastInk(bgHex) {
  const darkRatio = contrastRatio('#111111', bgHex);
  const lightRatio = contrastRatio('#ffffff', bgHex);
  return darkRatio >= lightRatio ? '#111111' : '#ffffff';
}

/**
 * Converts `balloon_bbox` (`px` or `normalized`) into clamped integer pixel bounds.
 */
export function resolveBboxPixels(bbox, imageWidth, imageHeight) {
  if (!bbox || typeof bbox !== 'object') {
    throw makeError('invalid_balloon_bbox', 'balloon_bbox object is required');
  }
  const isNormalized = bbox.unit === 'normalized';
  const rawX = Number(bbox.x) * (isNormalized ? imageWidth : 1);
  const rawY = Number(bbox.y) * (isNormalized ? imageHeight : 1);
  const rawW = Number(bbox.width) * (isNormalized ? imageWidth : 1);
  const rawH = Number(bbox.height) * (isNormalized ? imageHeight : 1);

  if (![rawX, rawY, rawW, rawH].every(Number.isFinite) || rawW <= 0 || rawH <= 0) {
    throw makeError('invalid_balloon_bbox', 'balloon_bbox dimensions must be positive finite numbers');
  }

  const x = clamp(Math.round(rawX), 0, Math.max(0, imageWidth - 2));
  const y = clamp(Math.round(rawY), 0, Math.max(0, imageHeight - 2));
  const width = clamp(Math.round(rawW), 2, Math.max(2, imageWidth - x));
  const height = clamp(Math.round(rawH), 2, Math.max(2, imageHeight - y));

  return { x, y, width, height };
}

/**
 * Samples interior perimeter pixels of a balloon bounding box to compute a clean,
 * median background fill color without picking up garbled center glyph ink.
 */
export function sampleBalloonBackground(rawPixels, imageWidth, imageHeight, channels, bboxPx) {
  const rs = [];
  const gs = [];
  const bs = [];

  const insetX = Math.min(Math.max(2, Math.floor(bboxPx.width * 0.06)), Math.floor(bboxPx.width / 3));
  const insetY = Math.min(Math.max(2, Math.floor(bboxPx.height * 0.08)), Math.floor(bboxPx.height / 3));
  const x0 = clamp(bboxPx.x + insetX, 0, imageWidth - 1);
  const x1 = clamp(bboxPx.x + bboxPx.width - 1 - insetX, x0, imageWidth - 1);
  const y0 = clamp(bboxPx.y + insetY, 0, imageHeight - 1);
  const y1 = clamp(bboxPx.y + bboxPx.height - 1 - insetY, y0, imageHeight - 1);

  const pushPx = (px, py) => {
    const idx = (py * imageWidth + px) * channels;
    if (idx >= 0 && idx + 2 < rawPixels.length) {
      rs.push(rawPixels[idx]);
      gs.push(rawPixels[idx + 1]);
      bs.push(rawPixels[idx + 2]);
    }
  };

  for (let px = x0; px <= x1; px += Math.max(1, Math.floor((x1 - x0) / 24))) {
    pushPx(px, y0);
    pushPx(px, y1);
  }
  for (let py = y0; py <= y1; py += Math.max(1, Math.floor((y1 - y0) / 16))) {
    pushPx(x0, py);
    pushPx(x1, py);
  }

  if (rs.length === 0) {
    return { r: 255, g: 255, b: 255, hex: '#ffffff' };
  }

  const median = (arr) => {
    const sorted = [...arr].sort((a, b) => a - b);
    return sorted[Math.floor(sorted.length / 2)];
  };

  const rgb = { r: median(rs), g: median(gs), b: median(bs) };
  return { ...rgb, hex: rgbToHex(rgb) };
}

function estimateTextWidth(text, sizePx, letterSpacing = 0) {
  const s = String(text || '');
  if (!s.length) return 0;
  let units = 0;
  for (const ch of s) {
    if (ch === ' ') units += 0.32;
    else if ('ilIjtf1|!.,:;\'"'.includes(ch)) units += 0.34;
    else if ('mwMW@#%'.includes(ch)) units += 0.82;
    else if (ch >= 'A' && ch <= 'Z') units += 0.64;
    else units += 0.56;
  }
  return units * sizePx + Math.max(0, s.length - 1) * letterSpacing;
}

/**
 * Word-wraps replacement dialogue cleanly inside a target width.
 */
export function wrapTextLines(text, maxWidthPx, fontSizePx, letterSpacing = 0) {
  const paragraphs = String(text ?? '').split(/\r?\n/);
  const lines = [];

  for (const para of paragraphs) {
    const words = para.trim().split(/\s+/).filter(Boolean);
    if (words.length === 0) {
      if (paragraphs.length > 1) lines.push('');
      continue;
    }

    let current = words[0];
    for (let i = 1; i < words.length; i += 1) {
      const candidate = `${current} ${words[i]}`;
      if (estimateTextWidth(candidate, fontSizePx, letterSpacing) <= maxWidthPx) {
        current = candidate;
      } else {
        lines.push(current);
        current = words[i];
      }
    }
    lines.push(current);
  }

  return lines.length ? lines : [''];
}

/**
 * Computes safe font size, line wrapping, and overflow diagnostics inside `bboxPx`.
 */
export function fitTextToBalloon({ text, bboxPx, fontSpec = {}, minSizePx = MIN_READABLE_FONT_PX }) {
  const padX = Math.max(6, Math.round(bboxPx.width * 0.08));
  const padY = Math.max(4, Math.round(bboxPx.height * 0.1));
  const innerWidth = Math.max(12, bboxPx.width - padX * 2);
  const innerHeight = Math.max(12, bboxPx.height - padY * 2);

  const letterSpacing = Number.isFinite(Number(fontSpec.letter_spacing)) ? Number(fontSpec.letter_spacing) : 0;
  const lineHeightRatio = Number.isFinite(Number(fontSpec.line_height)) && Number(fontSpec.line_height) > 0
    ? Number(fontSpec.line_height)
    : 1.18;

  let sizePx = Number.isFinite(Number(fontSpec.size_px)) && Number(fontSpec.size_px) > 0
    ? Number(fontSpec.size_px)
    : clamp(Math.round(bboxPx.height * 0.24), 12, 28);

  let lines = [];
  let fits = false;

  while (sizePx >= minSizePx) {
    lines = wrapTextLines(text, innerWidth, sizePx, letterSpacing);
    const totalHeight = lines.length * sizePx * lineHeightRatio;
    const widestLine = lines.reduce(
      (maxW, line) => Math.max(maxW, estimateTextWidth(line, sizePx, letterSpacing)),
      0,
    );
    if (totalHeight <= innerHeight && widestLine <= innerWidth) {
      fits = true;
      break;
    }
    if (sizePx === minSizePx) break;
    sizePx = Math.max(minSizePx, Math.floor(sizePx * 0.88) === sizePx ? sizePx - 1 : Math.floor(sizePx * 0.88));
  }

  return {
    sizePx,
    lineHeightRatio,
    letterSpacing,
    lines,
    fits,
    padX,
    padY,
    innerWidth,
    innerHeight,
  };
}

function normalizeTextForCompare(s) {
  return String(s || '')
    .toLowerCase()
    .replace(/[‘’]/g, "'")
    .replace(/[^a-z0-9'\s]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * Inspects OCR/vision observations and defect findings against authored dialogues
 * for a generated `Nano Banana 2.1` comic page without modifying the source image.
 */
export function inspectComicPage({
  findings = [],
  expectedDialogues = [],
  ocrObservations = [],
} = {}) {
  const normalizedFindings = [];

  for (const f of findings) {
    if (!f || typeof f !== 'object') continue;
    const defectType = COMIC_DEFECT_TYPES.includes(f.defect_type ?? f.issue_type)
      ? (f.defect_type ?? f.issue_type)
      : 'garbled_text';
    normalizedFindings.push({
      ...f,
      defect_type: defectType,
      target_text: f.target_text ?? f.normalized_text ?? f.expected_text ?? '',
    });
  }

  if (Array.isArray(expectedDialogues) && expectedDialogues.length > 0) {
    const obsByIndex = new Map();
    for (const obs of ocrObservations || []) {
      if (obs?.balloon_id) obsByIndex.set(obs.balloon_id, obs);
      else if (Number.isInteger(obs?.reading_order)) obsByIndex.set(obs.reading_order, obs);
    }

    for (let i = 0; i < expectedDialogues.length; i += 1) {
      const exp = expectedDialogues[i];
      const obs = obsByIndex.get(exp.balloon_id) ?? obsByIndex.get(exp.reading_order ?? i) ?? null;
      const expectedNorm = normalizeTextForCompare(exp.text);
      const observedNorm = normalizeTextForCompare(obs?.text ?? '');

      let detectedDefect = null;
      if (!obs || !observedNorm) {
        detectedDefect = 'missing_text';
      } else if (expectedNorm && observedNorm !== expectedNorm) {
        detectedDefect = exp.edited ? 'edited_dialogue' : 'garbled_text';
      } else if (obs.contrast_ratio !== undefined && Number(obs.contrast_ratio) < MIN_CONTRAST_RATIO) {
        detectedDefect = 'low_contrast';
      } else if (obs.wrong_font) {
        detectedDefect = 'wrong_font';
      }

      if (detectedDefect) {
        const alreadyCovered = normalizedFindings.some(
          (f) => (exp.patch_id && f.patch_id === exp.patch_id) ||
            (exp.balloon_id && f.balloon_id === exp.balloon_id),
        );
        if (!alreadyCovered) {
          normalizedFindings.push({
            patch_id: exp.patch_id ?? `patch_${i + 1}`,
            balloon_id: exp.balloon_id ?? null,
            defect_type: detectedDefect,
            balloon_bbox: exp.balloon_bbox ?? obs?.balloon_bbox,
            target_text: exp.text,
            observed_text: obs?.text ?? '',
            balloon_type: exp.balloon_type ?? 'speech',
            reading_order: exp.reading_order ?? i,
            speaker_entity_id: exp.speaker_entity_id ?? null,
            font_spec: exp.font_spec,
            infill_mode: exp.infill_mode,
          });
        }
      }
    }
  }

  return {
    needsCorrection: normalizedFindings.length > 0,
    defectCount: normalizedFindings.length,
    findings: normalizedFindings,
  };
}

/**
 * Builds and validates a `media.comic_balloon_patch/1` record from a defect finding
 * and sampled image pixel context.
 */
export function buildBalloonPatch({
  projectId,
  outputWorkspaceId,
  pageShotId,
  finding,
  index = 0,
  imageWidth,
  imageHeight,
  rawPixels,
  channels,
}) {
  const bbox = finding.balloon_bbox;
  const bboxPx = resolveBboxPixels(bbox, imageWidth, imageHeight);
  const sampledBg = sampleBalloonBackground(rawPixels, imageWidth, imageHeight, channels, bboxPx);

  const infillMode = finding.infill_mode ?? (
    finding.defect_type === 'low_contrast' || finding.defect_type === 'missing_text'
      ? 'sampled_background'
      : 'clean_infill'
  );
  const fillHex = infillMode === 'solid_white' ? '#ffffff' : sampledBg.hex;

  const requestedFont = finding.font_spec ?? {};
  const rawColor = requestedFont.color ?? '#111111';
  const rawRatio = contrastRatio(rawColor, fillHex);
  const resolvedColor = rawRatio >= MIN_CONTRAST_RATIO ? rawColor : pickHighContrastInk(fillHex);
  const finalRatio = contrastRatio(resolvedColor, fillHex);

  const normalizedText = String(finding.target_text ?? finding.normalized_text ?? '').trim();
  const fit = fitTextToBalloon({
    text: normalizedText,
    bboxPx,
    fontSpec: {
      ...requestedFont,
      size_px: requestedFont.size_px ?? clamp(Math.round(bboxPx.height * 0.24), 12, 26),
    },
  });

  const patchMode = finding.patch_mode ?? (
    finding.defect_type === 'edited_dialogue'
      ? 'text_edit'
      : finding.defect_type === 'missing_text' && finding.new_balloon
        ? 'new_balloon'
        : 'graphical_override'
  );

  const fontSpec = {
    family: requestedFont.family || DEFAULT_COMIC_FONT_FAMILY,
    size_px: fit.sizePx,
    weight: requestedFont.weight ?? 700,
    style: requestedFont.style ?? 'normal',
    align: requestedFont.align ?? 'center',
    color: resolvedColor,
    ...(Number.isFinite(Number(requestedFont.letter_spacing))
      ? { letter_spacing: Number(requestedFont.letter_spacing) }
      : {}),
    line_height: fit.lineHeightRatio,
  };

  const patch = {
    contract: 'media.comic_balloon_patch/1',
    patch_id: finding.patch_id || `patch_${pageShotId}_${index + 1}`,
    projectId,
    outputWorkspaceId,
    page_shot_id: pageShotId,
    patch_mode: patchMode,
    balloon_bbox: {
      x: Number(bbox.x),
      y: Number(bbox.y),
      width: Number(bbox.width),
      height: Number(bbox.height),
      ...(bbox.unit ? { unit: bbox.unit } : { unit: 'px' }),
    },
    infill_mode: infillMode,
    normalized_text: normalizedText,
    font_spec: fontSpec,
    contrast_ok: finalRatio >= MIN_CONTRAST_RATIO,
    balloon_type: finding.balloon_type ?? 'speech',
    reading_order: Number.isInteger(finding.reading_order) ? finding.reading_order : index,
    speaker_entity_id: finding.speaker_entity_id ?? null,
  };

  const validation = validateContract('media.comic_balloon_patch/1', patch);
  if (!validation.valid) {
    throw makeError('invalid_comic_balloon_patch', 'Generated balloon patch failed contract schema', 422, {
      errors: validation.errors,
    });
  }

  return {
    patch,
    meta: {
      bboxPx,
      fillHex,
      sampledBgHex: sampledBg.hex,
      contrastRatio: finalRatio,
      fit,
      defectType: finding.defect_type ?? 'graphical_override',
    },
  };
}

/**
 * Renders an opaque SVG infill + crisp typography overlay for all normalized patches.
 */
export function renderBalloonCorrectionSvg({ imageWidth, imageHeight, renderedPatches }) {
  const elements = [];

  for (const entry of renderedPatches) {
    const { patch, meta } = entry;
    const { bboxPx, fillHex, fit } = meta;
    const font = patch.font_spec;

    if (patch.infill_mode !== 'none' && patch.patch_mode !== 'native_preserved') {
      const rx = patch.balloon_type === 'caption' || patch.balloon_type === 'sfx' ? 4 : Math.min(18, Math.round(bboxPx.height * 0.25));
      const hasCaptionStroke = patch.balloon_type === 'caption' && bboxPx.width > 4 && bboxPx.height > 4;
      const rxInset = hasCaptionStroke ? 1 : 0;
      const rectX = bboxPx.x + rxInset;
      const rectY = bboxPx.y + rxInset;
      const rectW = Math.max(1, bboxPx.width - rxInset * 2);
      const rectH = Math.max(1, bboxPx.height - rxInset * 2);
      const strokeAttr = hasCaptionStroke
        ? `stroke="${escapeXml(font.color)}" stroke-width="1.5"`
        : '';
      elements.push(
        `<rect x="${rectX}" y="${rectY}" width="${rectW}" height="${rectH}" rx="${rx}" ry="${rx}" fill="${escapeXml(fillHex)}" fill-opacity="1" ${strokeAttr} />`,
      );
    }

    if (patch.normalized_text.length > 0 && patch.patch_mode !== 'native_preserved') {
      const lines = fit.lines;
      const lineStep = font.size_px * (font.line_height || 1.18);
      const totalBlockHeight = lines.length * lineStep;
      const startY = bboxPx.y + Math.max(fit.padY, (bboxPx.height - totalBlockHeight) / 2) + font.size_px * 0.82;

      const anchor = font.align === 'left' ? 'start' : font.align === 'right' ? 'end' : 'middle';
      const textX = font.align === 'left'
        ? bboxPx.x + fit.padX
        : font.align === 'right'
          ? bboxPx.x + bboxPx.width - fit.padX
          : bboxPx.x + bboxPx.width / 2;

      const fontFamilyAttr = `${escapeXml(font.family)}, Arial, Liberation Sans, DejaVu Sans, sans-serif`;
      const letterSpacingAttr = font.letter_spacing !== undefined ? ` letter-spacing="${font.letter_spacing}"` : '';

      const tspans = lines
        .map((line, li) => {
          const y = (startY + li * lineStep).toFixed(2);
          return `<tspan x="${textX.toFixed(2)}" y="${y}">${escapeXml(line || ' ')}</tspan>`;
        })
        .join('');

      elements.push(
        `<text font-family="${fontFamilyAttr}" font-size="${font.size_px}" font-weight="${escapeXml(String(font.weight ?? 700))}" font-style="${escapeXml(font.style ?? 'normal')}" text-anchor="${anchor}" fill="${escapeXml(font.color)}"${letterSpacingAttr}>${tspans}</text>`,
      );
    }
  }

  return Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${imageWidth}" height="${imageHeight}" viewBox="0 0 ${imageWidth} ${imageHeight}">${elements.join('')}</svg>`,
    'utf8',
  );
}

/**
 * Verifies on the actual composited raster buffer that:
 * - pixels outside all `balloon_bbox` regions are untouched (`outsideChangedPixels === 0`)
 * - pixels inside each `balloon_bbox` exhibit crisp foreground/background separation (`inkCoverage > 0`).
 */
export function inspectRenderedBboxes({
  renderedRaw,
  cleanRaw,
  width,
  height,
  channels,
  renderedPatches,
}) {
  const insideMask = new Uint8Array(width * height);
  const boxReports = [];

  for (const { patch, meta } of renderedPatches) {
    const { x, y, width: bw, height: bh } = meta.bboxPx;
    const fillRgb = parseHexColor(meta.fillHex) ?? { r: 255, g: 255, b: 255 };
    let inkPixels = 0;
    let changedPixels = 0;
    const totalBoxPixels = bw * bh;

    for (let py = y; py < y + bh && py < height; py += 1) {
      for (let px = x; px < x + bw && px < width; px += 1) {
        insideMask[py * width + px] = 1;
        const idx = (py * width + px) * channels;
        const dr = Math.abs(renderedRaw[idx] - cleanRaw[idx]);
        const dg = Math.abs(renderedRaw[idx + 1] - cleanRaw[idx + 1]);
        const db = Math.abs(renderedRaw[idx + 2] - cleanRaw[idx + 2]);
        if (dr + dg + db > 12) changedPixels += 1;

        const bgDist = Math.abs(renderedRaw[idx] - fillRgb.r) +
          Math.abs(renderedRaw[idx + 1] - fillRgb.g) +
          Math.abs(renderedRaw[idx + 2] - fillRgb.b);
        if (bgDist > 45) inkPixels += 1;
      }
    }

    const inkCoverage = totalBoxPixels > 0 ? inkPixels / totalBoxPixels : 0;
    const issues = [];
    if (!meta.fit.fits) issues.push('text_overflow');
    if (!patch.contrast_ok) issues.push('low_contrast');
    if (patch.normalized_text.length > 0 && patch.patch_mode !== 'native_preserved' && inkPixels === 0) {
      issues.push('missing_rendered_glyphs');
    }

    boxReports.push({
      patch_id: patch.patch_id,
      bboxPx: meta.bboxPx,
      changedPixels,
      inkPixels,
      inkCoverage: Number(inkCoverage.toFixed(4)),
      contrastRatio: meta.contrastRatio,
      fits: meta.fit.fits,
      issues,
    });
  }

  let outsideChangedPixels = 0;
  for (let p = 0; p < width * height; p += 1) {
    if (insideMask[p]) continue;
    const idx = p * channels;
    const diff = Math.abs(renderedRaw[idx] - cleanRaw[idx]) +
      Math.abs(renderedRaw[idx + 1] - cleanRaw[idx + 1]) +
      Math.abs(renderedRaw[idx + 2] - cleanRaw[idx + 2]);
    if (diff > 2) outsideChangedPixels += 1;
  }

  return {
    outsideChangedPixels,
    boxReports,
    passed: outsideChangedPixels === 0 && boxReports.every((b) => b.issues.length === 0),
  };
}

/**
 * Applies the Graphical Normalization & Correction Layer onto generated `Nano Banana 2.1`
 * comic page art without regenerating the artwork, executing a multi-turn
 * `render -> inspect -> adjust` loop up to `maxIterations`.
 */
export async function applyComicCorrectionLayer({
  imageBytes,
  projectId,
  outputWorkspaceId,
  pageShotId,
  findings = [],
  patches = [],
  maxIterations = 3,
  inspectAfterRender = null,
  inputFingerprintSha256 = null,
} = {}) {
  if (!Buffer.isBuffer(imageBytes) || imageBytes.length === 0) {
    throw makeError('comic_image_bytes_required', 'Non-empty comic page imageBytes Buffer is required', 400);
  }
  if (!projectId || !outputWorkspaceId || !pageShotId) {
    throw makeError('comic_patch_context_required', 'projectId, outputWorkspaceId, and pageShotId are required', 400);
  }

  // Clone input bytes so clean original is strictly untouched.
  const cleanCopy = Buffer.from(imageBytes);
  const cleanArtSha256 = sha256Hex(cleanCopy);

  const { data: cleanRaw, info } = await sharp(cleanCopy)
    .rotate()
    .ensureAlpha()
    .raw()
    .toBuffer({ resolveWithObject: true });

  const imageWidth = info.width;
  const imageHeight = info.height;
  const channels = info.channels;

  // Normalize incoming patches + findings into unified findings list
  const initialFindings = [
    ...findings,
    ...patches.map((p, idx) => ({
      patch_id: p.patch_id,
      patch_mode: p.patch_mode,
      defect_type: p.defect_type ?? 'edited_dialogue',
      balloon_bbox: p.balloon_bbox,
      infill_mode: p.infill_mode,
      target_text: p.normalized_text,
      font_spec: p.font_spec,
      balloon_type: p.balloon_type,
      reading_order: p.reading_order ?? idx,
      speaker_entity_id: p.speaker_entity_id ?? null,
    })),
  ];

  let workingFindings = initialFindings.map((f) => ({ ...f, font_spec: f.font_spec ? { ...f.font_spec } : undefined }));
  const inspectionHistory = [];
  let finalBytes = null;
  let finalRenderedPatches = [];
  let finalInspection = null;

  const limit = Math.max(1, Number(maxIterations) || 3);

  for (let iteration = 1; iteration <= limit; iteration += 1) {
    finalRenderedPatches = workingFindings.map((finding, index) =>
      buildBalloonPatch({
        projectId,
        outputWorkspaceId,
        pageShotId,
        finding,
        index,
        imageWidth,
        imageHeight,
        rawPixels: cleanRaw,
        channels,
      }),
    );

    const svgOverlay = renderBalloonCorrectionSvg({
      imageWidth,
      imageHeight,
      renderedPatches: finalRenderedPatches,
    });

    finalBytes = await sharp(cleanCopy)
      .rotate()
      .composite([{ input: svgOverlay, top: 0, left: 0 }])
      .png()
      .toBuffer();

    const { data: renderedRaw } = await sharp(finalBytes)
      .ensureAlpha()
      .raw()
      .toBuffer({ resolveWithObject: true });

    const pixelInspection = inspectRenderedBboxes({
      renderedRaw,
      cleanRaw,
      width: imageWidth,
      height: imageHeight,
      channels,
      renderedPatches: finalRenderedPatches,
    });

    const externalInspection = typeof inspectAfterRender === 'function'
      ? await inspectAfterRender({
          renderedBytes: finalBytes,
          iteration,
          patches: finalRenderedPatches.map((r) => r.patch),
          boxReports: pixelInspection.boxReports,
        })
      : null;

    const externalIssues = Array.isArray(externalInspection?.adjustments) ? externalInspection.adjustments : [];
    const needsAdjustment = !pixelInspection.passed || externalIssues.length > 0 || externalInspection?.passed === false;

    finalInspection = {
      iteration,
      pixelInspection,
      externalInspection,
      passed: !needsAdjustment,
    };
    inspectionHistory.push(finalInspection);

    if (!needsAdjustment || iteration === limit) {
      break;
    }

    // Apply adjustments for next render -> inspect -> adjust turn
    const adjByPatchId = new Map(externalIssues.map((a) => [a.patch_id, a]));
    workingFindings = workingFindings.map((f, idx) => {
      const built = finalRenderedPatches[idx];
      const boxReport = pixelInspection.boxReports[idx];
      const extAdj = adjByPatchId.get(built.patch.patch_id);
      const nextFont = { ...(built.patch.font_spec || {}) };
      let nextInfill = f.infill_mode ?? built.patch.infill_mode;
      let nextText = f.target_text ?? built.patch.normalized_text;

      if (boxReport?.issues.includes('text_overflow') || extAdj?.reason === 'text_overflow') {
        nextFont.size_px = Math.max(MIN_READABLE_FONT_PX, Math.floor(nextFont.size_px * 0.82));
      }
      if (boxReport?.issues.includes('low_contrast') || extAdj?.reason === 'low_contrast') {
        nextInfill = 'solid_white';
        nextFont.color = '#111111';
      }
      if (extAdj?.suggested_size_px) {
        nextFont.size_px = Number(extAdj.suggested_size_px);
      }
      if (extAdj?.suggested_color) {
        nextFont.color = extAdj.suggested_color;
      }
      if (extAdj?.suggested_infill_mode) {
        nextInfill = extAdj.suggested_infill_mode;
      }
      if (typeof extAdj?.normalized_text === 'string') {
        nextText = extAdj.normalized_text;
      }

      return {
        ...f,
        infill_mode: nextInfill,
        target_text: nextText,
        font_spec: nextFont,
      };
    });
  }

  const compositedSha256 = sha256Hex(finalBytes);
  const allFit = finalInspection.pixelInspection.boxReports.every((b) => b.fits);
  const allContrast = finalRenderedPatches.every((r) => r.patch.contrast_ok) &&
    finalInspection.pixelInspection.outsideChangedPixels === 0;

  const perceivableReceipt = buildPerceivableReceipt({
    validationId: `val_comic_${pageShotId}_${compositedSha256.slice(0, 12)}`,
    evidenceScope: 'local_render',
    inputFingerprintSha256: inputFingerprintSha256 || cleanArtSha256,
    outputSha256: compositedSha256,
    dimensions: [
      {
        check: 'svg_comic_lettering_fit',
        result: allFit ? 'passed' : 'failed',
        measuredValue: finalInspection.pixelInspection.boxReports.length,
        notes: allFit ? 'All replacement lettering fits within balloon bounds' : 'Text overflow detected in balloon bounds',
      },
      {
        check: 'comic_graphical_normalization_contrast',
        result: allContrast && finalInspection.passed ? 'passed' : 'failed',
        measuredValue: Math.min(
          ...finalRenderedPatches.map((r) => r.meta.contrastRatio),
          21,
        ),
        notes: finalInspection.passed ? 'Opaque infill + WCAG contrast verified' : 'Contrast or pixel boundary check failed',
      },
    ],
  });

  return {
    compositedBytes: finalBytes,
    compositedSha256,
    cleanArtSha256,
    width: imageWidth,
    height: imageHeight,
    patches: finalRenderedPatches.map((r) => r.patch),
    iterations: inspectionHistory.length,
    maxIterations: limit,
    inspectionHistory,
    perceivableReceipt,
  };
}
