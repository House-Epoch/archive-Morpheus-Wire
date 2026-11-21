/**
 * EntityTag — reusable colored pill for entity tags.
 *
 * Design matches the reference-tagger pill style:
 * rounded pill, semi-transparent colored bg, colored text + border.
 */

import { getEntityColor, getEntityDisplayName } from '../lib/entity-colors';

interface EntityTagProps {
  tag: string;
  /** Display name override — if omitted, derived from tag */
  name?: string;
  size?: 'sm' | 'md';
}

export function EntityTag({ tag, name, size = 'sm' }: EntityTagProps) {
  const colors = getEntityColor(tag);
  const displayName = name ?? getEntityDisplayName(tag);

  return (
    <span
      className={`inline-flex items-center font-medium uppercase tracking-wide rounded-full whitespace-nowrap ${
        size === 'sm'
          ? 'px-2 py-0.5 text-[10px]'
          : 'px-3 py-1 text-xs'
      }`}
      style={{
        backgroundColor: colors.bg,
        color: colors.text,
        border: `1px solid ${colors.border}`,
        boxShadow: `0 1px 2px rgba(0,0,0,0.2)`,
      }}
    >
      {displayName}
    </span>
  );
}
