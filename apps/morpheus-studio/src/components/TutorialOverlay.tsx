import { useMemo, useRef } from 'react';
import {
  EVENTS,
  Joyride,
  LIFECYCLE,
  STATUS,
  type EventData,
  type Step,
} from 'react-joyride';
import { useMorpheusStore } from '../store';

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
      'Your active project status sits up top — phase, gate, and a quick way back to your projects list.',
    skipBeacon: true,
  },
];

const PROJECT_STEPS: Step[] = [
  {
    target: '[data-tour="detail-panel"]',
    content:
      'Selected items render here with details, references, and edit affordances. Use the tabs to move between the cast, locations, props, frames, and final video.',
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
];

// Walkthrough of the media-tool functions that live on the timeline bar.
// The Select and Gap tools each open a right-click context menu; Joyride
// can't anchor to a menu that only exists while open, so those steps point
// at the tool pill and spell out every action the menu offers. The tour also
// switches the live tool mode as it reaches each step (see
// TIMELINE_STEP_TOOL_MODE) so the gap snap line and cursor actually change
// under the user while they read — interactive, not just narrated.
const TIMELINE_STEPS: Step[] = [
  {
    target: '[data-tour="timeline-overview"]',
    content:
      'This is your timeline — every frame and rendered video clip in the film lives here in order. Here is the full media toolkit for shaping them.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="timeline-media-toggle"]',
    content:
      'Switch the strip between each frame’s Image, its Prompt, and the rendered Video clip. Toggle "Display Dialogue" to show or hide the on-frame captions.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="timeline-tool-select"]',
    content:
      'Select tool — the default cursor. Click a clip to pick it; Shift-click to multi-select for batch work. Right-click any frame or clip to open its actions menu: on an image frame you get Edit, Regenerate, Upload frame, Revert, and History; on a video clip you get Extend clip, Add frame after, and Transition to next.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="timeline-tool-gap"]',
    content:
      'Gap tool — now active, so hover between two clips and a snap line marks the seam. Right-click that gap for its own menu: Extend left clip, Generate frame, Upload frame, or build a Transition across the gap. It’s how you insert new beats between existing clips.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="timeline-strip"]',
    content:
      'The strip itself. Back on the Select tool: double-click a frame to preview it full-size (or play the clip in Video view), and drag a video clip’s left/right handles to trim its in and out points — trimmed time stays out of the final cut.',
    skipBeacon: true,
  },
  {
    target: '[data-tour="timeline-minimap"]',
    content:
      'Jump anywhere fast with the minimap — handy once the timeline runs long. Click a segment or use the arrow keys to scrub.',
    skipBeacon: true,
  },
];

// As the timeline tour reaches a step, flip the live timeline cursor so the
// behaviour matches the narration: the Gap step turns on gap snapping, and
// the surrounding steps return to Select so the clip/frame right-click menu
// is the one that actually opens if the user tries it mid-tour.
const TIMELINE_STEP_TOOL_MODE: Record<string, 'select' | 'gap'> = {
  '[data-tour="timeline-tool-select"]': 'select',
  '[data-tour="timeline-tool-gap"]': 'gap',
  '[data-tour="timeline-strip"]': 'select',
};

export type TutorialSurface = 'home' | 'project' | 'timeline';

interface TutorialOverlayProps {
  /**
   * Run mode: 'home' (landing/home page), 'project' (workspace overview),
   * or 'timeline' (media-tool functions on the timeline bar).
   */
  surface: TutorialSurface;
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
 * (HelpMenu, Navigation, DetailPanel, AgentChat, TimelineBar). The
 * 'timeline' surface additionally drives the live timeline tool mode so
 * the Select/Gap walkthrough is interactive rather than narrated.
 */
export function TutorialOverlay({ surface, run, onFinish }: TutorialOverlayProps) {
  const setTimelineToolMode = useMorpheusStore((state) => state.setTimelineToolMode);
  // Tool mode the user had before the timeline tour started, restored when
  // it ends so the walkthrough doesn't silently leave them in Gap mode.
  const priorToolModeRef = useRef<'select' | 'gap' | null>(null);

  const steps = useMemo(() => {
    if (surface === 'timeline') return TIMELINE_STEPS;
    if (surface === 'project') return PROJECT_STEPS;
    return HOME_STEPS;
  }, [surface]);

  const handleEvent = (data: EventData) => {
    if (surface === 'timeline') {
      if (data.type === EVENTS.TOUR_START && priorToolModeRef.current === null) {
        priorToolModeRef.current = useMorpheusStore.getState().timelineToolMode;
      }
      // Flip the cursor as each step's tooltip appears so the strip behaves
      // the way the copy describes (gap snapping on the Gap step, etc.).
      if (data.lifecycle === LIFECYCLE.TOOLTIP) {
        const target = steps[data.index]?.target;
        const nextMode = typeof target === 'string' ? TIMELINE_STEP_TOOL_MODE[target] : undefined;
        if (nextMode) {
          setTimelineToolMode(nextMode);
        }
      }
    }

    const finished: string[] = [STATUS.FINISHED, STATUS.SKIPPED];
    if (finished.includes(data.status as string)) {
      if (surface === 'timeline' && priorToolModeRef.current !== null) {
        setTimelineToolMode(priorToolModeRef.current);
        priorToolModeRef.current = null;
      }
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
