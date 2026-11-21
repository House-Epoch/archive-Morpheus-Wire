"use client";

import * as Tabs from "@radix-ui/react-tabs";
import type { Act } from "@/lib/supabase";

interface ActTabsProps {
  acts: Act[];
  selectedActId: string | null;
  onSelectAct: (actId: string) => void;
  children: React.ReactNode;
}

export function ActTabs({
  acts,
  selectedActId,
  onSelectAct,
  children,
}: ActTabsProps) {
  const sortedActs = [...acts].sort((a, b) => a.act_number - b.act_number);
  
  const statusColors = {
    pending: "border-[var(--muted)]",
    approved: "border-[var(--secondary)]",
    rejected: "border-[var(--destructive)]",
  };
  
  return (
    <Tabs.Root
      value={selectedActId || undefined}
      onValueChange={onSelectAct}
      className="w-full"
    >
      <Tabs.List className="flex border-b border-[var(--border)] mb-4">
        {sortedActs.map((act) => (
          <Tabs.Trigger
            key={act.id}
            value={act.id}
            className={`
              px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors
              ${
                selectedActId === act.id
                  ? `${statusColors[act.status]} text-[var(--foreground)]`
                  : "border-transparent text-[var(--muted)] hover:text-[var(--foreground)]"
              }
            `}
          >
            <span className="flex items-center gap-2">
              <span className="glyph">
                {act.act_number === 1 ? "①" : act.act_number === 2 ? "②" : "③"}
              </span>
              Act {act.act_number}
              {act.status === "approved" && (
                <span className="text-[var(--secondary)]">✓</span>
              )}
            </span>
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      
      {sortedActs.map((act) => (
        <Tabs.Content key={act.id} value={act.id}>
          {children}
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
}

