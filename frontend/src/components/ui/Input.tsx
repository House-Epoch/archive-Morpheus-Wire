"use client";

import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { forwardRef, type InputHTMLAttributes } from "react";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  error?: boolean;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ className, error, ...props }, ref) => {
    return (
      <input
        ref={ref}
        className={twMerge(
          clsx(
            "w-full rounded-lg border bg-transparent px-3 py-2 text-base",
            "placeholder:text-[var(--muted)]",
            "focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-[var(--background)]",
            "disabled:opacity-50 disabled:cursor-not-allowed",
            {
              "border-[var(--border)] focus:border-[var(--primary)] focus:ring-[var(--primary)]":
                !error,
              "border-[var(--destructive)] focus:ring-[var(--destructive)]":
                error,
            }
          ),
          className
        )}
        {...props}
      />
    );
  }
);

Input.displayName = "Input";

interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  error?: boolean;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ className, error, ...props }, ref) => {
    return (
      <textarea
        ref={ref}
        className={twMerge(
          clsx(
            "w-full rounded-lg border bg-transparent px-3 py-2 text-base min-h-[100px]",
            "placeholder:text-[var(--muted)]",
            "focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-[var(--background)]",
            "disabled:opacity-50 disabled:cursor-not-allowed resize-y",
            {
              "border-[var(--border)] focus:border-[var(--primary)] focus:ring-[var(--primary)]":
                !error,
              "border-[var(--destructive)] focus:ring-[var(--destructive)]":
                error,
            }
          ),
          className
        )}
        {...props}
      />
    );
  }
);

Textarea.displayName = "Textarea";

interface LabelProps extends React.LabelHTMLAttributes<HTMLLabelElement> {}

export const Label = forwardRef<HTMLLabelElement, LabelProps>(
  ({ className, ...props }, ref) => {
    return (
      <label
        ref={ref}
        className={twMerge("text-sm font-medium", className)}
        {...props}
      />
    );
  }
);

Label.displayName = "Label";

