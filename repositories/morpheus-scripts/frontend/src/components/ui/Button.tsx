"use client";

import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { forwardRef, type ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "destructive";
  size?: "sm" | "md" | "lg";
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", children, ...props }, ref) => {
    return (
      <button
        ref={ref}
        className={twMerge(
          clsx(
            "inline-flex items-center justify-center rounded-lg font-medium transition-colors",
            "focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-[var(--background)]",
            "disabled:opacity-50 disabled:cursor-not-allowed",
            {
              // Variants
              "bg-[var(--primary)] text-white hover:opacity-90 focus:ring-[var(--primary)]":
                variant === "primary",
              "border border-[var(--border)] hover:border-[var(--primary)] focus:ring-[var(--primary)]":
                variant === "secondary",
              "hover:bg-[var(--card)] focus:ring-[var(--muted)]":
                variant === "ghost",
              "bg-[var(--destructive)] text-white hover:opacity-90 focus:ring-[var(--destructive)]":
                variant === "destructive",
              // Sizes
              "px-3 py-1.5 text-sm": size === "sm",
              "px-4 py-2 text-base": size === "md",
              "px-6 py-3 text-lg": size === "lg",
            }
          ),
          className
        )}
        {...props}
      >
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";

