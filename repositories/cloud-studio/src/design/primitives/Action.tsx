import type { ButtonHTMLAttributes, ReactNode } from 'react';

export type ActionVariant = 'primary' | 'secondary' | 'destructive' | 'link';

export type ActionProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ActionVariant;
  wide?: boolean;
  children: ReactNode;
};

const VARIANT_CLASS: Record<ActionVariant, string> = {
  primary: 'splash-button',
  secondary: 'cc-btn-quiet',
  destructive: 'cc-btn-quiet is-bad',
  link: 'splash-link',
};

/** Layer 3 Primitive: Action button preserving existing Studio visual classes. */
export function Action({
  variant = 'secondary',
  wide = false,
  className = '',
  type = 'button',
  children,
  ...rest
}: ActionProps) {
  const base = VARIANT_CLASS[variant];
  const cls = [base, variant === 'primary' && wide ? 'is-wide' : '', className].filter(Boolean).join(' ');
  return (
    <button type={type} className={cls} {...rest}>
      {children}
    </button>
  );
}

export type IconActionProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  label: string;
  children: ReactNode;
};

/** Layer 3 Primitive: Icon-only action requiring an explicit accessible name. */
export function IconAction({ label, className = '', type = 'button', children, ...rest }: IconActionProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={rest.title ?? label}
      className={['st-pop-close', className].filter(Boolean).join(' ')}
      {...rest}
    >
      {children}
    </button>
  );
}
