import React from 'react';
import { Users, MapPin, Package } from 'lucide-react';
import type { TabType } from '../types';
import { tabForWorldSection, worldSectionForTab, type WorldSectionId } from '../lib/projectJourney';

interface WorldSectionItem {
  id: WorldSectionId;
  label: string;
  icon: React.ComponentType<{ size?: number; className?: string }>;
}

const ITEMS: WorldSectionItem[] = [
  { id: 'characters', label: 'Characters', icon: Users },
  { id: 'locations', label: 'Locations', icon: MapPin },
  { id: 'props', label: 'Props', icon: Package },
];

export function WorldSwitcher({
  activeTab,
  onChange,
  counts,
}: {
  activeTab: TabType;
  onChange: (tab: TabType) => void;
  counts?: Partial<Record<WorldSectionId, number>>;
}) {
  const active = worldSectionForTab(activeTab);
  return (
    <div className="world-switcher" role="tablist" aria-label="World section" data-testid="world-switcher">
      <div className="world-switcher-track">
        {ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = active === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              className={`world-switcher-tab${isActive ? ' is-active' : ''}`}
              onClick={() => onChange(tabForWorldSection(item.id))}
            >
              <Icon size={14} className="world-switcher-icon" />
              <span className="world-switcher-label">{item.label}</span>
              {typeof counts?.[item.id] === 'number' ? (
                <span className="world-switcher-count">{counts[item.id]}</span>
              ) : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}

