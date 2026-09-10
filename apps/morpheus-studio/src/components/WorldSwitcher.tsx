import type { TabType } from '../types';
import { tabForWorldSection, worldSectionForTab, type WorldSectionId } from '../lib/projectJourney';

const ITEMS: Array<{ id: WorldSectionId; label: string }> = [
  { id: 'characters', label: 'Characters' },
  { id: 'locations', label: 'Locations' },
  { id: 'props', label: 'Props' },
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
      {ITEMS.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={active === item.id}
          className={`world-switcher-tab${active === item.id ? ' is-active' : ''}`}
          onClick={() => onChange(tabForWorldSection(item.id))}
        >
          <span>{item.label}</span>
          {typeof counts?.[item.id] === 'number' ? (
            <span className="world-switcher-count">{counts[item.id]}</span>
          ) : null}
        </button>
      ))}
    </div>
  );
}
