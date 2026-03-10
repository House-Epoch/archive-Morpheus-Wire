import { cn } from '../../lib/utils';
import { useState, type ReactNode } from 'react';

interface CollapsibleSectionProps {
  title: string;
  children: ReactNode;
  defaultOpen?: boolean;
  className?: string;
}

export function CollapsibleSection({ title, children, defaultOpen = true, className }: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <div className={cn('border-b border-border', className)}>
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between py-3 text-left hover:text-accent transition-colors"
      >
        <h3 className="text-sm font-semibold text-text-primary">{title}</h3>
        <span className={cn('text-text-muted transition-transform text-xs', open && 'rotate-180')}>
          &#9660;
        </span>
      </button>
      {open && <div className="pb-4 text-sm text-text-secondary leading-relaxed">{children}</div>}
    </div>
  );
}
