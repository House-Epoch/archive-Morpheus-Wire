import { useCallback, useEffect, useMemo, useState } from 'react';
import Joyride, { EVENTS, STATUS } from 'react-joyride';
import type { CallBackProps, Step } from 'react-joyride';

const TUTORIAL_STORAGE_KEY = 'morpheus:tutorial:completed';

function tutorialKey(userId: string | null): string {
  return `${TUTORIAL_STORAGE_KEY}:${userId || 'anon'}`;
}

export function readTutorialCompleted(userId: string | null): boolean {
  try {
    return window.localStorage.getItem(tutorialKey(userId)) === '1';
  } catch {
    return false;
  }
}

export function writeTutorialCompleted(userId: string | null, value: boolean): void {
  try {
    if (value) {
      window.localStorage.setItem(tutorialKey(userId), '1');
    } else {
      window.localStorage.removeItem(tutorialKey(userId));
    }
  } catch {
    /* ignore — private mode */
  }
}

interface TutorialOverlayProps {
  /** External flag — true to start the tour, false to dismiss. */
  run: boolean;
  /** Called when the tour finishes (skip / done / outside-click). */
  onFinish: () => void;
  userId: string | null;
}

/**
 * Studio onboarding tour. Each step targets a `data-tour="<id>"` element
 * placed throughout the app. Steps are intentionally ordered along the
 * user's first-time path: orient → workflow → cards → conversations →
 * help. We don't gate on the elements existing — joyride skips missing
 * targets with a warning rather than crashing, so a step pointing at
 * something the current view doesn't render just gets passed.
 */
export function TutorialOverlay({ run, onFinish, userId }: TutorialOverlayProps) {
  const [stepIndex, setStepIndex] = useState(0);

  // Reset step index whenever the tour boots so a re-run starts at 0.
  useEffect(() => {
    if (run) setStepIndex(0);
  }, [run]);

  const steps = useMemo<Step[]>(
    () => [
      {
        target: 'body',
        content: (
          <div>
            <strong style={{ fontSize: 16, color: '#0ea5e9' }}>Welcome to Morpheus Wire</strong>
            <p style={{ marginTop: 8, fontSize: 13, lineHeight: 1.45 }}>
              A 60-second tour of the studio. You can stop any time with{' '}
              <kbd style={{ padding: '2px 6px', background: '#1e293b', borderRadius: 4, fontSize: 11 }}>Esc</kbd>.
            </p>
          </div>
        ),
        placement: 'center',
        disableBeacon: true,
      },
      {
        target: '[data-tour="project-status"]',
        content: 'This is your project status — the current phase and what gate you\'re waiting on.',
        placement: 'bottom',
      },
      {
        target: '[data-tour="help-button"]',
        content:
          'The help menu lives here. From it you can re-launch this tour, leave alpha-tester feedback, or email support.',
        placement: 'bottom',
      },
      {
        target: '[data-tour="left-panel"]',
        content:
          'Left panel: cast, locations, props. As the pipeline runs, the entities your story needs land here as cards with images.',
        placement: 'right',
      },
      {
        target: '[data-tour="detail-panel"]',
        content:
          'Center stage. Each tab maps to a phase output: outline, storyboard, frames, video. Click any card to focus it for a chat command.',
        placement: 'left',
      },
      {
        target: '[data-tour="agent-panel"]',
        content:
          'Right panel — Morpheus chat. Type natural-language commands like "regenerate the opening frame" or "switch the lead to their second outfit" and the agent edits the project.',
        placement: 'left',
      },
      {
        target: '[data-tour="conversations-trigger"]',
        content:
          'Conversations: chat threads persist across sessions. Click the chevron to switch threads or start a new one.',
        placement: 'bottom',
      },
      {
        target: '[data-tour="agent-mode"]',
        content:
          'Mode pills change what the agent does: Suggest = discuss, Apply = edit text + rehydrate graph, Regenerate = re-render media.',
        placement: 'top',
      },
      {
        target: 'body',
        content: (
          <div>
            <strong style={{ fontSize: 14 }}>You\'re ready.</strong>
            <p style={{ marginTop: 6, fontSize: 13, lineHeight: 1.45 }}>
              Drop a source script or seed idea into a new project to start the pipeline,
              then ask the chat anything natural — <em>"what cast is in scene 1?"</em>,{' '}
              <em>"give me a wider shot of the opening frame"</em>.
            </p>
            <p style={{ marginTop: 6, fontSize: 12, color: '#94a3b8' }}>
              Re-launch this tour any time from the <strong>?</strong> button in the header.
            </p>
          </div>
        ),
        placement: 'center',
      },
    ],
    [],
  );

  const handleCallback = useCallback(
    (data: CallBackProps) => {
      const { status, type, index } = data;
      // Advance our controlled stepIndex on STEP_AFTER + TARGET_NOT_FOUND
      // so a missing data-tour target doesn't strand the whole tour.
      if (type === EVENTS.STEP_AFTER || type === EVENTS.TARGET_NOT_FOUND) {
        setStepIndex(index + 1);
      }
      if (status === STATUS.FINISHED || status === STATUS.SKIPPED) {
        writeTutorialCompleted(userId, true);
        onFinish();
      }
    },
    [onFinish, userId],
  );

  if (!run) return null;
  return (
    <Joyride
      steps={steps}
      run
      stepIndex={stepIndex}
      callback={handleCallback}
      continuous
      showProgress
      showSkipButton
      scrollToFirstStep
      disableOverlayClose={false}
      hideCloseButton={false}
      styles={{
        options: {
          primaryColor: '#0ea5e9',
          backgroundColor: '#0f172a',
          textColor: '#f1f5f9',
          arrowColor: '#0f172a',
          overlayColor: 'rgba(2, 6, 12, 0.72)',
          zIndex: 9999,
        },
        tooltip: {
          borderRadius: 14,
          fontSize: 13,
          padding: 16,
        },
        tooltipContent: {
          padding: '6px 0',
        },
        buttonNext: {
          background: '#0ea5e9',
          color: '#fff',
          fontSize: 12,
          padding: '8px 14px',
          borderRadius: 8,
        },
        buttonBack: {
          color: '#94a3b8',
          fontSize: 12,
        },
        buttonSkip: {
          color: '#64748b',
          fontSize: 11,
        },
      }}
    />
  );
}
