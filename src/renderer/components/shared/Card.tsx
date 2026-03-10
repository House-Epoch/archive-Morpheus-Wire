import { cn } from '../../lib/utils';
import type { HTMLAttributes } from 'react';

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  hover?: boolean;
}

export function Card({ hover = false, className, children, ...props }: CardProps) {
  return (
    <div
      className={cn(
        'rounded-xl border border-border bg-bg-card p-4',
        hover && 'cursor-pointer transition-colors hover:bg-bg-card-hover hover:border-accent/30',
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
