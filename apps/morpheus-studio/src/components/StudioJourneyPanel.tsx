import { useEffect } from 'react';
import { useMorpheusStore } from '../store';
import { journeySectionForTab } from '../lib/projectJourney';
import { DetailPanel as LegacyDetailPanel } from './DetailPanel';
import { ProjectJourneyTabs } from './ProjectJourneyTabs';
import { WorldSwitcher } from './WorldSwitcher';
import './studioJourney.css';

/**
 * Client-facing shell around the mature DetailPanel.
 *
 * DetailPanel keeps the existing internal tabs because those ids are pipeline
 * contracts used by uploads, media review and recovery. This shell translates
 * them into the simpler Project / World / Frames / Video journey and groups
 * Cast / Locations / Props under one World step without throwing away their
 * existing production tooling.
 */
export function StudioJourneyPanel() {
  const { activeTab, setActiveTab, entities } = useMorpheusStore();
  const section = journeySectionForTab(activeTab);
  const safeEntities = entities ?? [];
  const counts = {
    characters: safeEntities.filter((entity) => entity.type === 'cast').length,
    locations: safeEntities.filter((entity) => entity.type === 'location').length,
    props: safeEntities.filter((entity) => entity.type === 'prop').length,
  };

  useEffect(() => {
    // Output is an export action now, not a destination in the creative journey.
    if (activeTab === 'output') setActiveTab('outline');
  }, [activeTab, setActiveTab]);

  return (
    <section className="studio-journey-panel" data-testid="studio-journey-panel">
      <ProjectJourneyTabs activeTab={activeTab} onChange={setActiveTab} />
      {section === 'world' ? (
        <WorldSwitcher activeTab={activeTab} onChange={setActiveTab} counts={counts} />
      ) : null}
      <div className="studio-journey-panel-content">
        <LegacyDetailPanel />
      </div>
    </section>
  );
}
