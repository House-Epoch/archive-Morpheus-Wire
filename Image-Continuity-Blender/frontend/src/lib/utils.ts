import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(date: string | Date): string {
  return new Date(date).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function getSeverityColor(severity: string): string {
  switch (severity) {
    case 'critical':
      return 'text-red-600 bg-red-100';
    case 'high':
      return 'text-orange-600 bg-orange-100';
    case 'medium':
      return 'text-yellow-600 bg-yellow-100';
    case 'low':
      return 'text-green-600 bg-green-100';
    default:
      return 'text-gray-600 bg-gray-100';
  }
}

export function getStatusColor(status: string): string {
  switch (status) {
    case 'pending':
      return 'text-gray-600 bg-gray-100';
    case 'analyzing':
    case 'in_progress':
    case 'executing':
      return 'text-blue-600 bg-blue-100';
    case 'needs_edit':
      return 'text-orange-600 bg-orange-100';
    case 'editing':
      return 'text-purple-600 bg-purple-100';
    case 'verified':
    case 'completed':
    case 'success':
      return 'text-green-600 bg-green-100';
    case 'approved':
      return 'text-emerald-600 bg-emerald-100';
    case 'failed':
      return 'text-red-600 bg-red-100';
    default:
      return 'text-gray-600 bg-gray-100';
  }
}

export function getEntityTypeIcon(type: string): string {
  switch (type) {
    case 'character':
      return '👤';
    case 'location':
      return '🏠';
    case 'prop':
      return '🎭';
    default:
      return '📦';
  }
}

export function parseFrameNumber(filename: string): number | null {
  const match = filename.match(/^(\d+)\.(\d+)\./);
  if (match) {
    return parseFloat(`${match[1]}.${match[2]}`);
  }
  return null;
}

