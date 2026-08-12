import { useCallback, useMemo, useState } from 'react';
import { Check, Copy } from 'lucide-react';

/**
 * Everything that goes into one frame's picture, shown beside it.
 *
 * The frame card used to show a single composition line. The rest of the
 * authored node — who is in the shot and in which state, where the camera is
 * and why it faces that way, the light, the weather, the sound, the palette,
 * and the packaged prompt actually sent to the renderer — travelled in the
 * payload and was never rendered. When a picture comes back wrong, the reason
 * is in one of those fields, so the card has to show them.
 *
 * Deliberately schema-agnostic: the known keys are ordered first because that
 * is the order someone reads a shot in, and anything Story Atom adds later
 * still appears, at the bottom, without an edit here.
 */

/** Read order: who and what, then the camera, then the world, then the result. */
const FIELD_ORDER = [
  'references',
  'subjects',
  'cast_age_state',
  'props',
  'prop_state',
  'location',
  'shot',
  'view',
  'angle',
  'focus',
  'composition',
  'position',
  'bearing',
  'motion_phase',
  'light',
  'weather',
  'palette_roles',
  'sound',
  'sfx_lettering',
  'dialogue',
  'delivery_order',
  'gutter_jump',
  'shape',
  'size',
  'description',
  'image_prompt',
  'video_prompt',
] as const;

/** Structural bookkeeping — true of the graph, not of the picture. */
const HIDDEN_FIELDS = new Set(['id', 'cid', 'tags', 'page_id', 'source_events', 'evt_id']);

/**
 * Raw fields that `references` already states, resolved.
 *
 * The node records its cast as an unsplit phrase ("cast_keeper at
 * age_keeper_adult") and again, parsed, under `references`. Rendering both puts
 * the same fact on the card twice in two shapes, which reads as two facts and
 * invites the question of which one the renderer used. The resolved one wins;
 * it is the one that picks the reference image.
 */
const SUPERSEDED_BY_REFERENCES = new Set([
  'subjects',
  'cast_age_state',
  'props',
  'prop_state',
  'location',
]);

function labelFor(key: string): string {
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase())
    .replace(/\bId\b/g, 'ID')
    .replace(/\bSfx\b/g, 'SFX');
}

function isEmpty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === 'string') return value.trim() === '';
  if (Array.isArray(value)) return value.length === 0;
  if (typeof value === 'object') return Object.keys(value as object).length === 0;
  return false;
}

/** One value as the lines a reader should see. */
function renderValue(value: unknown): string[] {
  if (value === null || value === undefined) return [];
  if (typeof value === 'string') return value.trim() ? [value.trim()] : [];
  if (typeof value === 'number' || typeof value === 'boolean') return [String(value)];

  if (Array.isArray(value)) {
    return value.flatMap((entry) => renderValue(entry));
  }

  if (typeof value === 'object') {
    const record = value as Record<string, unknown>;
    // A reference triple reads as one line, not three rows: "who · at what age
    // · in which state" is a single fact about this shot.
    const triple = ['cast_id', 'age_id', 'state_id']
      .map((key) => String(record[key] ?? '').trim())
      .filter(Boolean);
    if (triple.length > 0 && 'cast_id' in record) return [triple.join('  ·  ')];

    // An edge: what it points at and why.
    if ('to' in record) {
      const target = String(record.to ?? '').trim();
      const kind = String(record.type ?? '').trim();
      const evidence = String(record.evidence ?? '').trim();
      const head = kind ? `${kind} → ${target}` : target;
      return [evidence ? `${head} — ${evidence}` : head];
    }

    // An alias or any other small record.
    return Object.entries(record)
      .filter(([, entry]) => !isEmpty(entry))
      .map(([key, entry]) => `${labelFor(key)}: ${renderValue(entry).join(', ')}`);
  }

  return [String(value)];
}

interface DetailRow {
  key: string;
  label: string;
  lines: string[];
  /** Prose long enough to want its own block rather than an inline value. */
  block: boolean;
}

function buildRows(atom: Record<string, unknown>): DetailRow[] {
  const keys = Object.keys(atom);
  const hasReferences = !isEmpty(atom.references);
  const ordered = [
    ...FIELD_ORDER.filter((key) => keys.includes(key)),
    ...keys.filter((key) => !(FIELD_ORDER as readonly string[]).includes(key)).sort(),
  ];

  const rows: DetailRow[] = [];
  for (const key of ordered) {
    if (HIDDEN_FIELDS.has(key) || key.endsWith('_display')) continue;
    if (hasReferences && SUPERSEDED_BY_REFERENCES.has(key)) continue;
    const value = atom[key];
    if (isEmpty(value)) continue;

    // `references` is a group, not a value: flatten it into the rows a reader
    // expects to see (cast, props, location) rather than a nested object.
    if (key === 'references' && typeof value === 'object' && !Array.isArray(value)) {
      const references = value as Record<string, unknown>;
      for (const [name, entry] of Object.entries(references)) {
        if (isEmpty(entry)) continue;
        const lines = renderValue(entry);
        if (lines.length === 0) continue;
        rows.push({ key: `references.${name}`, label: labelFor(name), lines, block: false });
      }
      continue;
    }

    const lines = renderValue(value);
    if (lines.length === 0) continue;
    const block = lines.join(' ').length > 90;
    rows.push({ key, label: labelFor(key), lines, block });
  }
  return rows;
}

function asPlainText(rows: DetailRow[]): string {
  return rows.map((row) => `${row.label}: ${row.lines.join('\n  ')}`).join('\n');
}

interface FrameAtomDetailsProps {
  atom: Record<string, unknown> | undefined;
  /** Shown above the fields when the node carries no prompt of its own. */
  fallbackText?: string;
  label?: string;
}

export function FrameAtomDetails({ atom, fallbackText, label = 'frame details' }: FrameAtomDetailsProps) {
  const rows = useMemo(() => (atom ? buildRows(atom) : []), [atom]);
  const [copied, setCopied] = useState(false);

  const copyText = useMemo(
    () => (rows.length > 0 ? asPlainText(rows) : (fallbackText || '').trim()),
    [rows, fallbackText],
  );

  const copy = useCallback(
    (event: React.MouseEvent) => {
      // The whole card opens a lightbox on click. Without this, copying the
      // prompt also throws the reader into a full-screen image.
      event.stopPropagation();
      event.preventDefault();
      if (!copyText) return;
      void navigator.clipboard?.writeText(copyText).then(
        () => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1600);
        },
        () => setCopied(false),
      );
    },
    [copyText],
  );

  if (rows.length === 0 && !fallbackText) return null;

  return (
    <div className="frame-atom">
      <button
        type="button"
        className={`frame-atom-copy${copied ? ' is-copied' : ''}`}
        onClick={copy}
        title={copied ? 'Copied' : `Copy ${label}`}
        aria-label={copied ? 'Copied to clipboard' : `Copy ${label} to clipboard`}
      >
        {copied ? <Check size={13} /> : <Copy size={13} />}
      </button>
      <div
        className="frame-atom-scroll"
        // Scrolling inside the card must not also drag the card's click
        // handler along with it.
        onClick={(event) => event.stopPropagation()}
      >
        {rows.length === 0 ? (
          <p className="frame-atom-fallback">{fallbackText}</p>
        ) : (
          <dl className="frame-atom-rows">
            {rows.map((row) => (
              <div key={row.key} className={`frame-atom-row${row.block ? ' is-block' : ''}`}>
                <dt>{row.label}</dt>
                <dd>
                  {row.lines.map((line, index) => (
                    <span key={`${row.key}-${index}`}>{line}</span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </div>
  );
}

export default FrameAtomDetails;
