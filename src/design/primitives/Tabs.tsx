import { useRef, type KeyboardEvent } from 'react';

export type TabOption<T extends string> = {
  id: T;
  label: string;
  title?: string;
};

type Props<T extends string> = {
  items: ReadonlyArray<TabOption<T>>;
  value: T;
  onChange: (id: T) => void;
  prefix: string;
  label: string;
  className?: string;
  controls: (id: T) => string;
  /** data-testid for each tab: this prefix plus the tab's id. */
  testIdPrefix?: string;
};

/** Layer 3 Primitive: Accessible roving-tabindex tab list. */
export function TabList<T extends string>({
  items,
  value,
  onChange,
  prefix,
  label,
  className = 'st-tabs',
  controls,
  testIdPrefix,
}: Props<T>) {
  const row = useRef<HTMLDivElement>(null);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = items.findIndex((x) => x.id === value);
    const next =
      e.key === 'ArrowRight'
        ? (i + 1) % items.length
        : e.key === 'ArrowLeft'
          ? (i - 1 + items.length) % items.length
          : e.key === 'Home'
            ? 0
            : e.key === 'End'
              ? items.length - 1
              : -1;
    if (next < 0) return;
    e.preventDefault();
    onChange(items[next].id);
    row.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  };
  return (
    <div ref={row} className={className} role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {items.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          id={prefix + t.id}
          aria-selected={value === t.id}
          aria-controls={controls(t.id)}
          tabIndex={value === t.id ? 0 : -1}
          title={t.title}
          data-testid={testIdPrefix ? testIdPrefix + t.id : undefined}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}
