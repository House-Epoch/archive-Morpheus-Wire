import { useEffect, useState } from 'react';
import { useUIStore } from '../../stores/ui-store';
import { useProjectStore } from '../../stores/project-store';
import { Tag } from '../shared/Tag';
import { cn } from '../../lib/utils';
import { api } from '../../ipc/renderer-api';
import type { CharacterRow, LocationRow, FactionRow, PropRow, NarrativeRow } from '../../types/electron';

// CLR decision: consistent entity-type-based colors
const ENTITY_COLORS: Record<string, 'green' | 'blue' | 'purple' | 'yellow' | 'red'> = {
  character: 'green',
  location: 'blue',
  faction: 'purple',
  prop: 'yellow',
  narrative: 'red',
};

// Hash-based color for narrative variety
const TAG_COLORS = ['green', 'blue', 'purple', 'yellow', 'red'] as const;
type TagColor = (typeof TAG_COLORS)[number];

function entityColor(name: string): TagColor {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = ((hash << 5) - hash + name.charCodeAt(i)) | 0;
  }
  return TAG_COLORS[Math.abs(hash) % TAG_COLORS.length];
}

export function RightSidebar() {
  const { rightSidebarVisible, rightSidebarContent, setRightSidebarContent } = useUIStore();
  const { bibleSummary, metadata } = useProjectStore();
  const [characters, setCharacters] = useState<CharacterRow[]>([]);
  const [locations, setLocations] = useState<LocationRow[]>([]);
  const [factions, setFactions] = useState<FactionRow[]>([]);
  const [props, setProps] = useState<PropRow[]>([]);
  const [narratives, setNarratives] = useState<NarrativeRow[]>([]);

  useEffect(() => {
    if (!metadata) return;
    api.entities.getCharacters().then(setCharacters);
    api.entities.getLocations().then(setLocations);
    api.entities.getFactions().then(setFactions);
    api.entities.getProps().then(setProps);
    api.entities.getNarratives().then(setNarratives);
  }, [metadata]);

  if (!rightSidebarVisible) return null;

  const hasEntities = characters.length > 0 || locations.length > 0 || factions.length > 0 || props.length > 0;

  return (
    <aside className="w-48 border-l border-border bg-bg-primary shrink-0 flex flex-col">
      {/* Tab selector */}
      <div className="flex border-b border-border">
        <button
          onClick={() => setRightSidebarContent('entities')}
          className={cn(
            'flex-1 py-2.5 text-xs font-medium transition-colors',
            rightSidebarContent === 'entities' ? 'text-accent border-b-2 border-accent' : 'text-text-muted hover:text-text-secondary',
          )}
        >
          Entities
        </button>
        <button
          onClick={() => setRightSidebarContent('narratives')}
          className={cn(
            'flex-1 py-2.5 text-xs font-medium transition-colors',
            rightSidebarContent === 'narratives' ? 'text-accent border-b-2 border-accent' : 'text-text-muted hover:text-text-secondary',
          )}
        >
          Narratives
        </button>
      </div>

      <div className="p-3 flex flex-col gap-3 overflow-y-auto">
        {rightSidebarContent === 'entities' ? (
          <>
            {characters.length > 0 && (
              <EntitySection label="Characters" count={characters.length} color={ENTITY_COLORS.character}>
                {characters.map((c) => (
                  <Tag key={c.id} label={c.name} color={ENTITY_COLORS.character} />
                ))}
              </EntitySection>
            )}
            {locations.length > 0 && (
              <EntitySection label="Locations" count={locations.length} color={ENTITY_COLORS.location}>
                {locations.map((l) => (
                  <Tag key={l.id} label={l.name} color={ENTITY_COLORS.location} />
                ))}
              </EntitySection>
            )}
            {factions.length > 0 && (
              <EntitySection label="Factions" count={factions.length} color={ENTITY_COLORS.faction}>
                {factions.map((f) => (
                  <Tag key={f.id} label={f.name} color={ENTITY_COLORS.faction} />
                ))}
              </EntitySection>
            )}
            {props.length > 0 && (
              <EntitySection label="Props" count={props.length} color={ENTITY_COLORS.prop}>
                {props.map((p) => (
                  <Tag key={p.id} label={p.name} color={ENTITY_COLORS.prop} />
                ))}
              </EntitySection>
            )}
            {!hasEntities && (
              <p className="text-xs text-text-muted py-4 text-center">No entities yet</p>
            )}
          </>
        ) : (
          <>
            {narratives.length > 0 ? (
              <div className="flex flex-col gap-1">
                {narratives.map((n) => (
                  <Tag key={n.id} label={n.name} color={entityColor(n.name)} />
                ))}
              </div>
            ) : (
              <p className="text-xs text-text-muted py-4 text-center">No narratives yet</p>
            )}
          </>
        )}
      </div>
    </aside>
  );
}

function EntitySection({ label, count, color, children }: {
  label: string;
  count: number;
  color: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <p className="text-xs text-text-muted mb-1.5">
        {label} <span className="text-[10px]">({count})</span>
      </p>
      <div className="flex flex-wrap gap-1">{children}</div>
    </div>
  );
}
