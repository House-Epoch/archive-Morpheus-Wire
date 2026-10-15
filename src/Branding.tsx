import { useState } from 'react';

const FILES = [
  { file: 'morpheus-mark-animated.svg', name: 'Animated mark', kind: 'SVG · loops one full turn', preview: true },
  { file: 'morpheus-mark.svg', name: 'Mark', kind: 'SVG', preview: true },
  { file: 'morpheus-wordmark.svg', name: 'Wordmark', kind: 'SVG · on dark · uses Manrope', preview: true },
  { file: 'morpheus-wordmark-light-bg.svg', name: 'Wordmark', kind: 'SVG · on light · uses Manrope', preview: true, light: true },
  { file: 'morpheus-app-icon.png', name: 'App icon', kind: 'PNG · 512 px', preview: true },
  { file: 'morpheus-app-icon.ico', name: 'App icon', kind: 'ICO · Windows, 16–256 px', preview: false },
];

const COLORS = [
  { name: 'Night', hex: '#0B0E14' },
  { name: 'Slate', hex: '#151B25' },
  { name: 'Violet', hex: '#7B5CFF' },
  { name: 'Dream', hex: '#4DC9FF' },
  { name: 'Lilac', hex: '#C4A6FF' },
  { name: 'Periwinkle', hex: '#B9C6FF' },
  { name: 'Ice', hex: '#8DF0FF' },
  { name: 'Cloud', hex: '#F4F6FA' },
];

const TYPE = [
  { name: 'Manrope', use: 'Wordmark, headings and the app', href: 'https://fonts.google.com/specimen/Manrope', sample: 'MORPHEUS' },
  { name: 'JetBrains Mono', use: 'Code, timecodes, small labels', href: 'https://fonts.google.com/specimen/JetBrains+Mono', sample: '00:10 · v0.5.0' },
];

/** The team's brand files: the mark (still and animated), the wordmark, the icon, colours and type. */
export function Branding() {
  const [copied, setCopied] = useState<string | null>(null);
  const copy = (hex: string) => {
    void navigator.clipboard?.writeText(hex).then(() => { setCopied(hex); window.setTimeout(() => setCopied(null), 1400); });
  };
  return (
    <div className="brand" data-testid="branding">
      <div className="brand-files">
        {FILES.map((f) => (
          <a key={f.file} className="brand-file" href={`/brand/${f.file}`} download={f.file}>
            <span className={`brand-preview${'light' in f ? ' is-light' : ''}`}>{f.preview ? <img src={`/brand/${f.file}`} alt="" /> : <span className="brand-ico">.ico</span>}</span>
            <b>{f.name}</b>
            <small>{f.kind}</small>
          </a>
        ))}
      </div>
      <h2>Colour</h2>
      <div className="brand-colors">
        {COLORS.map((c) => (
          <button key={c.hex} type="button" className="brand-color" onClick={() => copy(c.hex)} title="Copy">
            <i style={{ background: c.hex }} />
            <b>{c.name}</b>
            <small>{copied === c.hex ? 'Copied' : c.hex}</small>
          </button>
        ))}
      </div>
      <h2>Type</h2>
      <div className="brand-type">
        {TYPE.map((t) => (
          <a key={t.name} className="brand-font" href={t.href} target="_blank" rel="noreferrer">
            <span style={{ fontFamily: `'${t.name}', sans-serif` }}>{t.sample}</span>
            <b>{t.name}</b>
            <small>{t.use} · free (SIL Open Font License) ↗</small>
          </a>
        ))}
      </div>
    </div>
  );
}
