import { BookOpen, Download, FileText, Globe2, LayoutGrid, Play } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useMorpheusStore } from '../store';
import { projectExecutionForDisplay } from './workerActivityState';
import type { TabType } from '../types';
import {
  journeyAuthoringProgress,
  journeyProgressLabel,
  journeySectionAvailable,
  journeySectionForTab,
  journeySectionsForScopes,
  journeyWorkingSection,
  preferredWorldTab,
  type JourneySectionId,
} from '../lib/projectJourney';
import './studioJourneyAttention.css';

const ICONS: Record<JourneySectionId, React.ElementType> = {
  project: FileText,
  world: Globe2,
  frames: LayoutGrid,
  pages: BookOpen,
  video: Play,
};

export function ProjectJourneyTabs({
  activeTab,
  onChange,
  compact = false,
  showExport = true,
}: {
  activeTab: TabType;
  onChange: (tab: TabType) => void;
  compact?: boolean;
  showExport?: boolean;
}) {
  const [localOutlineActive, setLocalOutlineActive] = useState(false);
  const {
    entities = [],
    storyboardFrames = [],
    timelineFrames = [],
    comicPages = [],
    currentProject,
    executionState,
    workers = [],
    reports,
    projectDocument,
    setIsExportWizardOpen,
  } = useMorpheusStore();

  useEffect(() => {
    const onRunState = (event: Event) => {
      setLocalOutlineActive(Boolean((event as CustomEvent<{ active?: boolean }>).detail?.active));
    };
    window.addEventListener('morpheus:local-outline-run-state', onRunState);
    return () => window.removeEventListener('morpheus:local-outline-run-state', onRunState);
  }, []);

  const counts = {
    characters: entities.filter((entity) => entity.type === 'cast').length,
    locations: entities.filter((entity) => entity.type === 'location').length,
    props: entities.filter((entity) => entity.type === 'prop').length,
  };
  const worldCount = counts.characters + counts.locations + counts.props;
  const frameCount = storyboardFrames.length;
  const videoCount = timelineFrames.filter((frame) => Boolean(frame.videoUrl)).length + (reports?.finalExport ? 1 : 0);
  const pageCount = comicPages.length;
  // Older persisted projects can still carry only the singular projectScope.
  // Treat it as a one-item scope list until hydration normalizes the project so
  // a legacy comic never falls through to the unknown/film-shaped journey.
  const journeyScopes = currentProject?.projectScopes?.length
    ? currentProject.projectScopes
    : currentProject?.projectScope
      ? [currentProject.projectScope]
      : undefined;
  const activeSection = journeySectionForTab(activeTab);
  const authoring = journeyAuthoringProgress(projectExecutionForDisplay(workers, executionState));
  const dialogueNeedsAttention = Boolean(projectDocument?.dialogueExtraction?.needsAttention);
  const workingSection = authoring || localOutlineActive || dialogueNeedsAttention
    ? 'project' : journeyWorkingSection(currentProject?.status, journeyScopes);
  const progressLabel = localOutlineActive ? 'Writing outline'
    : authoring?.label ?? (dialogueNeedsAttention ? 'Story needs repair' : journeyProgressLabel(currentProject?.status, journeyScopes));
  // Film export remains owned by the existing Video workspace. Comic output has
  // no Video destination, so Pages exposes the same export wizard only after a
  // real comic deliverable exists.
  const pageExportReady = activeSection === 'pages' && Boolean(reports?.comicPagesZip || reports?.comicPdf);
  // One client-facing World cue replaces three glowing mechanical entity tabs.
  // This is the optional moment to add reference images before generation.
  const worldNeedsAttention = !authoring && !localOutlineActive && currentProject?.status === 'entity_review' && worldCount > 0;

  return (
    <nav
      className={`project-journey-tabs${compact ? ' is-compact' : ''}`}
      aria-label="Project journey"
      data-testid="project-journey-tabs"
    >
      <div className="project-journey-track">
        {journeySectionsForScopes(journeyScopes).map((section) => {
          const Icon = ICONS[section.id];
          const active = activeSection === section.id;
          const showProgress = workingSection === section.id && (authoring || localOutlineActive || currentProject?.status !== 'complete');
          const working = showProgress && (authoring?.working ?? (!dialogueNeedsAttention || localOutlineActive));
          const attention = section.id === 'world' && worldNeedsAttention;
          const available = journeySectionAvailable(section.id, {
            status: currentProject?.status,
            scopes: journeyScopes,
            worldCount,
            frameCount,
            videoCount,
            pageCount,
          });
          return (
            <button
              key={section.id}
              type="button"
              className={[
                'project-journey-tab',
                active ? 'is-active' : '',
                working ? 'is-working' : '',
                attention ? 'is-attention' : '',
                available ? 'is-available' : 'is-upcoming',
              ].filter(Boolean).join(' ')}
              aria-current={active ? 'page' : undefined}
              aria-disabled={!available}
              data-section={section.id}
              data-available={available ? 'true' : 'false'}
              data-attention={attention ? 'true' : 'false'}
              title={attention ? 'World — add your own images here if you have them' : section.label}
              onClick={() => {
                if (!available) return;
                if (section.id === 'world') {
                  onChange(preferredWorldTab(activeTab, counts));
                  return;
                }
                onChange(section.tab);
              }}
            >
              <Icon size={compact ? 14 : 15} aria-hidden="true" />
              <span className="project-journey-label">{section.label}</span>
              {showProgress ? <span className="project-journey-state">{progressLabel}</span> : null}
            </button>
          );
        })}
      </div>
      {showExport && pageExportReady ? (
        <button
          type="button"
          className="project-journey-export"
          onClick={() => setIsExportWizardOpen(true)}
          title="Download comic files"
        >
          <Download size={14} aria-hidden="true" />
          <span>Export</span>
        </button>
      ) : null}
    </nav>
  );
}
