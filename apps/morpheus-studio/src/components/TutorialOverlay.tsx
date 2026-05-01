import { useMemo } from 'react';
import {
  Joyride,
  STATUS,
  type EventData,
  type Step,
} from 'react-joyride';

const TOUR_STORAGE_KEY = 'morpheus.studioTour.completedAt';

const HOME_STEPS: Step[] = [
  {
    target: '[data-tour="help-button"]',
    content:
      'Help and feedback live here. Open it any time to leave a note for the internal team.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="project-status"]',
    content:
      'Your active build status sits up top — phase, gate, and a quick way back to your projects list.',
    skipBeacon: true,
  },
];

const PROJECT_STEPS: Step[] = [
  {
    target: '[data-tour="left-panel"]',
    content:
      'The build flow lives on the left. Pick a tab to see the cast, locations, props, storyboard, or final video.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="detail-panel"]',
    content:
      'Selected items render here with details, references, and edit affordances.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="agent-panel"]',
    content:
      'Talk to Morpheus on the right. Ask for changes, request regens, or have it walk you through what it just did.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="conversations-trigger"]',
    content:
      'Multiple conversations per project — useful for keeping a clean channel for "edit this frame" vs "talk through the story".',
    skipBeacon: true,
  },
  {
    target: '[data-tour="agent-mode"]',
    content:
      'Switch how Morpheus engages: focus on one item, suggest changes, apply edits, or regenerate from scratch.',
    skipBeacon: true,
  },
];

interface TutorialOverlayProps {
  /** Run mode: 'home' (landing/home page) or 'project' (workspace). */
  surface: 'home' | 'project';
  run: boolean;
  onFinish: () => void;
}

/**
 * Studio onboarding tour. Re-implemented on react-joyride@3 after the
 * v2 → React 19 incompatibility took it offline. v3 changed the API:
 * `Joyride` is a named export, the callback is `onEvent` (not
 * `callback`), and the event payload reports `status` directly.
 *
 * Steps point at the data-tour anchors scattered through the app
 * (HelpMenu, Navigation, LeftPanel, DetailPanel, AgentChat).
 */
export function TutorialOverlay({ surface, run, onFinish }: TutorialOverlayProps) {
  const steps = useMemo(
    () => (surface === 'project' ? PROJECT_STEPS : HOME_STEPS),
    [surface],
  );

  const handleEvent = (data: EventData) => {
    const finished: string[] = [STATUS.FINISHED, STATUS.SKIPPED];
    if (finished.includes(data.status as string)) {
      try {
        window.localStorage.setItem(TOUR_STORAGE_KEY, new Date().toISOString());
      } catch {
        // localStorage may be disabled (Safari private mode); ignore.
      }
      onFinish();
    }
  };

  return (
    <Joyride
      steps={steps}
      run={run}
      continuous
      onEvent={handleEvent}
      options={{
        showProgress: true,
        buttons: ['back', 'skip', 'primary'],
        overlayClickAction: false,
        primaryColor: '#7d8cff',
        backgroundColor: '#0e1116',
        textColor: '#f4f4f5',
        arrowColor: '#0e1116',
        overlayColor: 'rgba(2, 4, 10, 0.65)',
        zIndex: 1000,
      }}
      locale={{
        back: 'Back',
        close: 'Close',
        last: 'Done',
        next: 'Next',
        skip: 'Skip tour',
      }}
    />
  );
}

export const TUTORIAL_COMPLETED_KEY = TOUR_STORAGE_KEY;
