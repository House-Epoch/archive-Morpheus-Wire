import { useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, Clipboard, Info, Sparkles, Type } from 'lucide-react';
import { MW_COLORS, Wordmark } from '../MorpheusLogo';
import { NewsPostRenderer } from '../news/NewsPostRenderer';
import type { NewsPost } from '../../lib/newsMore';

interface BrandingTabProps {
  supportEmail: string;
}

const TYPOGRAPHY_SAMPLES = [
  { label: 'Display', tag: 'h1', size: 36, weight: 800, sample: 'Dream. Prompt. See.' },
  { label: 'Headline', tag: 'h2', size: 24, weight: 750, sample: 'Cinematic AI for short-form film.' },
  { label: 'Subhead', tag: 'h3', size: 18, weight: 700, sample: 'Reference-driven scenes' },
  { label: 'Body', tag: 'p', size: 14, weight: 400, sample: 'Morpheus Wire turns a single prompt into a fully realised reference project — cast, locations, props, storyboard, and the final cut.' },
  { label: 'Caption', tag: 'span', size: 12, weight: 600, sample: 'Caption / meta · used on cards' },
] as const;

const PILL_VARIANTS = [
  { label: 'Active', className: 'mw-pill mw-pill-active', icon: <CheckCircle2 size={12} /> },
  { label: 'Warning', className: 'mw-pill mw-pill-warning', icon: <AlertTriangle size={12} /> },
  { label: 'Info', className: 'mw-pill mw-pill-info', icon: <Info size={12} /> },
  { label: 'Accent', className: 'mw-pill mw-pill-accent', icon: <Sparkles size={12} /> },
] as const;

const SAMPLE_POST: NewsPost = {
  id: 'sample',
  title: 'Storyboard checkpoints now show source manifests inline.',
  slug: 'sample',
  eyebrow: 'Pipeline',
  summary:
    'Reviewers can read the gate context without leaving the page — links resolve in the same surface, with phase metadata pre-loaded.',
  blocks: [
    { type: 'paragraph', content: 'Every checkpoint now includes its source manifest as an inline reference, so reviewers see the exact phase output that produced the proposal.' },
    { type: 'heading', content: 'What changed', attrs: { level: 3 } },
    { type: 'bullet', content: 'Phase 3 storyboard checkpoint now embeds the scene graph snapshot.' },
    { type: 'bullet', content: 'Phase 5 frame review surfaces the contributing reference set per shot.' },
    { type: 'paragraph', content: 'Approval gates remain unchanged.' },
  ],
  cover_image_url: null,
  status: 'published',
  featured: false,
  sort_order: 100,
  published_at: null,
  created_at: null,
  updated_at: null,
};

export function BrandingTab({ supportEmail }: BrandingTabProps) {
  const [copied, setCopied] = useState<string | null>(null);

  const copy = async (label: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(label);
      window.setTimeout(() => setCopied((current) => (current === label ? null : current)), 1500);
    } catch {
      // ignore — clipboard requires a user gesture in some browsers
    }
  };

  return (
    <div className="branding-tab">
      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">Identity</p>
          <h3>Logo &amp; wordmark</h3>
        </header>
        <div className="branding-logo-grid">
          <div className="branding-logo-tile">
            <div className="branding-logo-preview" data-bg="dark">
              <Wordmark size={48} tagline="Dream · Prompt · See" />
            </div>
            <span>Wordmark on dark</span>
          </div>
          <div className="branding-logo-tile">
            <div className="branding-logo-preview" data-bg="light">
              <Wordmark size={48} tagline="Dream · Prompt · See" />
            </div>
            <span>Wordmark on light</span>
          </div>
          <div className="branding-logo-tile">
            <div className="branding-logo-preview" data-bg="dark">
              <img src="/morpheus-icon-canonical.svg" alt="Morpheus Wire icon" width={56} height={56} />
            </div>
            <span>Icon only</span>
          </div>
        </div>
      </section>

      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">Color tokens</p>
          <h3>Brand palette</h3>
        </header>
        <div className="branding-color-grid">
          {Object.entries(MW_COLORS).map(([name, value]) => (
            <button
              key={name}
              type="button"
              className="branding-color-swatch"
              onClick={() => void copy(`mw.${name}`, value)}
              title={`Copy ${value}`}
            >
              <span className="branding-color-fill" style={{ background: value }} aria-hidden="true" />
              <div className="branding-color-meta">
                <strong>mw.{name}</strong>
                <code>{value}</code>
              </div>
              <span className="branding-color-copy" aria-hidden="true">
                {copied === `mw.${name}` ? <Check size={12} /> : <Clipboard size={12} />}
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">Typography</p>
          <h3>Type scale</h3>
        </header>
        <div className="branding-type-grid">
          {TYPOGRAPHY_SAMPLES.map((sample) => (
            <div key={sample.label} className="branding-type-row">
              <div className="branding-type-meta">
                <Type size={12} />
                <strong>{sample.label}</strong>
                <code>
                  {sample.tag} · {sample.size}px · {sample.weight}
                </code>
              </div>
              <div
                className="branding-type-sample"
                style={{ fontSize: sample.size, fontWeight: sample.weight, lineHeight: 1.25 }}
              >
                {sample.sample}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">Status pills</p>
          <h3>Pill &amp; badge variants</h3>
        </header>
        <div className="branding-pill-row">
          {PILL_VARIANTS.map((variant) => (
            <span key={variant.label} className={variant.className}>
              {variant.icon}
              {variant.label}
            </span>
          ))}
        </div>
      </section>

      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">News post renderer</p>
          <h3>Block kitchen sink</h3>
        </header>
        <p className="branding-section-sub">
          Same renderer used by the public News &amp; More page and the editor preview. Any
          typography or spacing change here propagates everywhere posts are shown.
        </p>
        <div className="branding-renderer-frame">
          <NewsPostRenderer post={SAMPLE_POST} variant="full" />
        </div>
      </section>

      <section className="admin-console-card branding-section">
        <header className="branding-section-head">
          <p className="admin-console-eyebrow">Support</p>
          <h3>Where users reach us</h3>
        </header>
        <p className="branding-section-sub">
          The support email is sourced from <code>AuthBootstrapPayload.supportEmail</code> and
          surfaces on the News &amp; More page, the Profile page, and inside the studio's help
          menu.
        </p>
        <p className="branding-support-pill">
          <Sparkles size={12} />
          <a href={`mailto:${supportEmail}`}>{supportEmail}</a>
        </p>
      </section>
    </div>
  );
}
