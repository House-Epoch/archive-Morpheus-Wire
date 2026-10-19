/**
 * ProviderBadge — small pill badge showing the active AI model/provider name.
 * Used in DualTimeline track headers to indicate which model powers generation.
 */

interface ProviderBadgeProps {
  /** Provider / model display name, e.g. "Nano Banana 2", "ElevenLabs" */
  provider: string;
  /** Optional icon element rendered before the label */
  icon?: React.ReactNode;
}

export function ProviderBadge({ provider, icon }: ProviderBadgeProps) {
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-zinc-800 border border-zinc-700 text-[10px] font-medium text-zinc-400 select-none whitespace-nowrap">
      {icon && <span className="shrink-0 w-3 h-3 flex items-center justify-center">{icon}</span>}
      {provider}
    </span>
  );
}
