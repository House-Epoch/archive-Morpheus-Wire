// Cloud port of pipeline/media_style.py, pinned to the execution reference below.
// Only the execution layer owns prompt construction. No UI or source-repository writes.
export const EXECUTION_SOURCE = Object.freeze({
  repository: 'House-Epoch/morpheuswire-local-electron',
  commit: '49b5ca9d144d03674e7d73a6c379886c85d8e656',
  path: 'pipeline/media_style.py',
  blob: '2f2a2afbaf1a47eafa882501725b335a0e9b203f',
});

export const MEDIA_STYLE_PREFIX = Object.freeze({
  new_digital_anime: 'anime modern, a high-fidelity, polished 2D digital anime illustration aesthetic with clean, defined linework, smooth gradient shading, and advanced photorealistic material rendering. ',
  live_retro_grain: 'live action, refined fine-grain vintage analog film emulation. ',
  chiaroscuro_live: 'live action, high-contrast cinematic film aesthetic with crushed black levels and a subtle 35mm film grain. ',
  chiaroscuro_3d: '3D computer generated graphic art, unreal video game asset render, high-contrast aesthetic with crushed black levels. ',
  chiaroscuro_anime: 'anime modern, high-fidelity polished 2D digital anime illustration aesthetic, high-contrast rendering. ',
  black_ink_anime: 'anime, gritty 2D cel-shaded animation aesthetic with thick, variable-weight black ink outlines, set against a stylized retro broadcast film grain. ',
  live_soft_light: 'live action, 35mm cinematic film aesthetic with shallow depth of field, gentle film grain, and a vintage studio grade. ',
  live_clear: 'live action, modern digital photography aesthetic captured with ultra-sharp clinical resolution and pristine clarity. ',
  claymation: 'claymation, handcrafted stop-motion clay animation aesthetic with sculpted plasticine surfaces, subtle thumbprint texture, and miniature practical-set depth. ',
  '2d_animation': '2D animation, clean flat-color cel animation aesthetic with confident uniform linework, simple graphic shapes, and smooth painted backgrounds. ',
  western_comic: 'western comic, inked comic-book illustration aesthetic with bold variable-weight outlines, expressive hatching, and flat halftone-accented color fills. ',
});
export const DEFAULT_MEDIA_STYLE = 'live_clear';
export const defaultMediaStyleForScope = scope => String(scope || '').trim().toLowerCase() === 'comic' ? 'western_comic' : DEFAULT_MEDIA_STYLE;
export function resolveMediaStylePrefix(explicit, style) {
  const prefix = String(explicit || '').trim();
  if (prefix) return prefix;
  const slug = String(style || '').trim();
  if (Object.hasOwn(MEDIA_STYLE_PREFIX, slug)) return MEDIA_STYLE_PREFIX[slug].trim();
  return !slug || !/\s/u.test(slug) ? MEDIA_STYLE_PREFIX[DEFAULT_MEDIA_STYLE].trim() : slug;
}
export function stripLeadingMediaStylePrefix(prompt, prefix) {
  const body = String(prompt || '').trim(), lead = String(prefix || '').trim();
  return lead && body.toLowerCase().startsWith(lead.toLowerCase()) ? body.slice(lead.length).trimStart() : body;
}
export function composeGenerationPrompt(style, preset, details) {
  const lead = String(style || '').trim();
  return [lead, stripLeadingMediaStylePrefix(preset, lead), stripLeadingMediaStylePrefix(details, lead)].filter(Boolean).join('\n').trim();
}
export function leadWithMediaStylePrefix(prompt, prefix) {
  const lead = String(prefix || '').trim(), body = String(prompt || '').trim();
  return !lead || body.toLowerCase().startsWith(lead.toLowerCase()) ? body : `${lead} ${body}`.trim();
}
export const FRAME_STILL_PRESET = 'A single film frame captured mid-action, composed by a cinematographer: ' +
  'camera at a deliberate height and lens, subjects caught inside their movement, ' +
  'faces doing what the direction says. ' +
  'The reference images carry identity, wardrobe, props and place; they may bear ' +
  'label chips, captions, view tags such as orb_000 or rad_120, grids or frames ' +
  'that are metadata for the operator: never reproduce any text, label, caption, ' +
  'watermark, chip or grid line from a reference. No lettering anywhere in the ' +
  'picture unless the subject description names a sign and its words.';
export const restylePrompt = style => 'Convert image 1 to a different rendering medium. Target medium and finish: ' + String(style || '').trim() + '\n' +
  "Keep everything else identical: the composition, camera angle and framing, the subject's identity, face, body and species, their pose and expression, " +
  'their wardrobe, every prop and background element, and the position of all of them in the frame. Do not add or remove anything, do not re-pose, ' +
  're-frame, crop or zoom, and do not change the aspect ratio. Only the way the picture is made changes.';
