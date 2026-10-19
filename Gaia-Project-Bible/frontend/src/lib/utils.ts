import { type ClassValue, clsx } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatDate(date: string | Date): string {
  return new Date(date).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric'
  })
}

export function formatPercent(value: number): string {
  return `${Math.round(value)}%`
}

export function parseTag(tag: string): { prefix: string; name: string } {
  const parts = tag.split('_')
  const prefix = parts[0] + '_'
  const name = parts.slice(1).join('_')
  return { prefix, name }
}

export function generateTag(prefix: string, name: string): string {
  const cleanName = name.toUpperCase().replace(/[^A-Z0-9]/g, '_')
  return `${prefix}${cleanName}`
}

