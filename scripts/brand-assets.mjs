// Brand files for the team console (public/brand), drawn with the same ribbon maths as the app's
// animated mark (apps/morpheus-studio/src/components/MorpheusLogo.tsx):
//   morpheus-mark.svg           the static icon: the single-line loop
//   morpheus-mark-animated.svg  the mark turning, as in the app (SVG animation, no script)
//   morpheus-wordmark.svg       the mark over MORPHEUS / WIRE, as on the launch splash (dark backgrounds)
//   morpheus-wordmark-light-bg.svg  the same for light backgrounds
// Run: node scripts/brand-assets.mjs
import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const out = fileURLToPath(new URL('../public/brand/', import.meta.url));
mkdirSync(out, { recursive: true });

const COLORS = { primary: '#7B5CFF', dream: '#4DC9FF' };
const WRAPS = { high: 24, med: 16 };
const PERIOD_S = (Math.PI * 2) / 0.8; // one full turn, as RIBBON_PERIOD_S in the app

function geometry(density) {
  const N = WRAPS[density];
  const total = N * 60;
  const pts = [];
  for (let i = 0; i <= total; i++) {
    const v = (i / total) * 2 * Math.PI * N;
    const x = 40 * Math.sin(v);
    const y = -15 * Math.cos(v) + 26 * Math.cos(3 * v) - 12 * Math.cos(2 * v);
    const z = 16 * Math.sin(2 * v);
    const delta = 0.35 * Math.sin(v / N);
    pts.push([x, y * Math.cos(delta) - z * Math.sin(delta), y * Math.sin(delta) + z * Math.cos(delta)]);
  }
  return pts;
}

function path(pts, time, digits) {
  const rot = time * 0.8;
  const cos = Math.cos(rot);
  const sin = Math.sin(rot);
  return `M ${pts.map(([x, y, z]) => `${(50 + x).toFixed(digits)},${(50 + y * cos - z * sin).toFixed(digits)}`).join(' L ')} Z`;
}

const defs = (id) => `<defs>
    <linearGradient id="${id}g" x1="0%" y1="50%" x2="100%" y2="50%"><stop offset="0%" stop-color="${COLORS.primary}"/><stop offset="100%" stop-color="${COLORS.dream}"/></linearGradient>
    <filter id="${id}f" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="1.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>`;

// Still: the single-line loop icon (Story house brand board), in the splash's lilac-to-cyan.
const high = geometry('high');
writeFileSync(`${out}morpheus-mark.svg`, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2048 2048" width="512" height="512" fill="none">
  <title>Morpheus Wire</title>
  <defs>
    <linearGradient id="mg" x1="180" y1="1024" x2="1860" y2="1024" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#C4A6FF"/><stop offset="0.55" stop-color="#B9C6FF"/><stop offset="1" stop-color="#8DF0FF"/></linearGradient>
  </defs>
  <path d="M 756 842 C 640 640 520 410 390 382 C 250 352 222 700 222 1025 C 222 1465 248 1760 318 1820 C 420 1625 590 1080 756 842 C 850 645 930 548 1024 548 C 1118 548 1200 645 1286 842 C 1448 615 1575 400 1686 382 C 1830 358 1814 700 1814 1025 C 1814 1460 1787 1760 1734 1820 C 1610 1625 1468 1080 1286 842 C 1192 1012 1116 1068 1024 1068 C 928 1068 850 1014 756 842 Z" stroke="url(#mg)" stroke-width="136" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
`);

// Turning: one full turn sampled into keyframes that the SVG plays on a loop.
const med = geometry('med');
const FRAMES = 40;
const frames = Array.from({ length: FRAMES + 1 }, (_, i) => path(med, (i / FRAMES) * PERIOD_S, 1));
writeFileSync(`${out}morpheus-mark-animated.svg`, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="512" height="512">
  <title>Morpheus Wire</title>
  ${defs('a')}
  <g filter="url(#af)"><path d="${frames[0]}" fill="none" stroke="url(#ag)" stroke-width="0.55" opacity="0.75" stroke-linejoin="round">
    <animate attributeName="d" dur="${PERIOD_S.toFixed(3)}s" repeatCount="indefinite" calcMode="linear" values="${frames.join(';')}"/>
  </path></g>
</svg>
`);

// Wordmark: the mark over the name, as the launch splash sets it. One for dark backgrounds (light
// text), one for light backgrounds (night text, the deeper end of the gradient).
const wordmark = (id, name, text, wire) => writeFileSync(`${out}${name}`, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 300" width="640" height="600">
  <title>Morpheus Wire</title>
  ${defs(id)}
  <linearGradient id="${id}t" x1="0%" y1="50%" x2="100%" y2="50%">${wire.map((c, i) => `<stop offset="${(i / (wire.length - 1)) * 100}%" stop-color="${c}"/>`).join('')}</linearGradient>
  <g transform="translate(85 10) scale(1.5)" filter="url(#${id}f)"><path d="${path(high, 0, 2)}" fill="none" stroke="url(#${id}g)" stroke-width="0.6" opacity="0.6" stroke-linejoin="round"/></g>
  <text x="160" y="232" text-anchor="middle" font-family="Manrope, 'Segoe UI', sans-serif" font-size="30" font-weight="700" letter-spacing="10" fill="${text}">MORPHEUS</text>
  <text x="160" y="262" text-anchor="middle" font-family="Manrope, 'Segoe UI', sans-serif" font-size="14" font-weight="600" letter-spacing="12" fill="url(#${id}t)">WIRE</text>
</svg>
`);
wordmark('w', 'morpheus-wordmark.svg', '#F4F6FA', ['#C4A6FF', '#B9C6FF', '#8DF0FF']);
wordmark('l', 'morpheus-wordmark-light-bg.svg', '#0B0E14', ['#7B5CFF', '#4DC9FF']);

console.log('brand files written to public/brand');
