import type { InputHTMLAttributes, SelectHTMLAttributes, ReactNode } from 'react';

type BaseFieldProps = {
  id: string;
  label: string;
  error?: string | null;
  children: ReactNode;
};

/** Layer 3 Primitive: Labeled control wrapper with explicit accessible error relation. */
export function Field({ id, label, error, children }: BaseFieldProps) {
  const errId = error ? `${id}-error` : undefined;
  return (
    <div style={{ display: 'grid', gap: 4 }}>
      <label htmlFor={id} style={{ fontSize: 12, fontWeight: 600 }}>
        {label}
      </label>
      {children}
      {error ? (
        <p id={errId} className="splash-error" role="alert" style={{ margin: 0 }}>
          {error}
        </p>
      ) : null}
    </div>
  );
}

export type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  error?: string | null;
};

export function TextField({ id, label, error, ...inputProps }: TextFieldProps) {
  return (
    <Field id={id} label={label} error={error}>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        {...inputProps}
      />
    </Field>
  );
}

export type SelectFieldProps = SelectHTMLAttributes<HTMLSelectElement> & {
  id: string;
  label: string;
  error?: string | null;
  children: ReactNode;
};

export function SelectField({ id, label, error, children, ...selectProps }: SelectFieldProps) {
  return (
    <Field id={id} label={label} error={error}>
      <select
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        {...selectProps}
      >
        {children}
      </select>
    </Field>
  );
}
