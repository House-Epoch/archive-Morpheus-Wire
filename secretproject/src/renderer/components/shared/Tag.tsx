import { cn } from '../../lib/utils';

interface TagProps {
  label: string;
  color?: 'green' | 'blue' | 'purple' | 'yellow' | 'red' | 'gray';
  active?: boolean;
  onClick?: () => void;
}

const colorMap = {
  green: 'bg-green-900/40 text-green-400 border-green-700/50',
  blue: 'bg-blue-900/40 text-blue-400 border-blue-700/50',
  purple: 'bg-purple-900/40 text-purple-400 border-purple-700/50',
  yellow: 'bg-yellow-900/40 text-yellow-400 border-yellow-700/50',
  red: 'bg-red-900/40 text-red-400 border-red-700/50',
  gray: 'bg-bg-tertiary text-text-secondary border-border',
};

export function Tag({ label, color = 'gray', active = false, onClick }: TagProps) {
  return (
    <span
      onClick={onClick}
      className={cn(
        'inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-medium',
        colorMap[color],
        active && 'ring-1 ring-accent',
        onClick && 'cursor-pointer hover:opacity-80',
      )}
    >
      {label}
    </span>
  );
}
