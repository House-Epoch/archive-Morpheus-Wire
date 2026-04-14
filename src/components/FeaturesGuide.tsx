import { useEffect, useMemo, useState } from 'react';

interface GuideStep {
  id: string;
  target: string;
  title: string;
  description: string;
}

interface FeaturesGuideProps {
  open: boolean;
  steps: GuideStep[];
  onComplete(): void;
  onSkip(): void;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

export function FeaturesGuide({ open, steps, onComplete, onSkip }: FeaturesGuideProps) {
  const [stepIndex, setStepIndex] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);

  const currentStep = steps[stepIndex] ?? null;

  useEffect(() => {
    if (!open) {
      setStepIndex(0);
    }
  }, [open]);

  useEffect(() => {
    if (!open || !currentStep) {
      setRect(null);
      return;
    }

    const syncRect = () => {
      const target = document.querySelector<HTMLElement>(`[data-guide-id="${currentStep.target}"]`);
      if (!target) {
        setRect(null);
        return;
      }
      target.scrollIntoView({ block: 'center', behavior: 'smooth' });
      setRect(target.getBoundingClientRect());
    };

    syncRect();
    window.addEventListener('resize', syncRect);
    window.addEventListener('scroll', syncRect, true);
    return () => {
      window.removeEventListener('resize', syncRect);
      window.removeEventListener('scroll', syncRect, true);
    };
  }, [currentStep, open]);

  const calloutStyle = useMemo(() => {
    if (!rect) {
      return {
        top: '50%',
        left: '50%',
        transform: 'translate(-50%, -50%)',
      };
    }

    const left = clamp(rect.left + rect.width / 2 - 170, 24, window.innerWidth - 364);
    const top = clamp(rect.bottom + 24, 24, window.innerHeight - 260);
    return { top: `${top}px`, left: `${left}px` };
  }, [rect]);

  if (!open || !currentStep) {
    return null;
  }

  return (
    <div className="guide-overlay" role="dialog" aria-modal="true">
      <div className="guide-backdrop" />
      {rect ? (
        <>
          <div
            className="guide-spotlight"
            style={{
              top: `${rect.top - 10}px`,
              left: `${rect.left - 10}px`,
              width: `${rect.width + 20}px`,
              height: `${rect.height + 20}px`,
            }}
          />
          <div
            className="guide-cursor"
            style={{
              top: `${rect.bottom - 6}px`,
              left: `${rect.right - 12}px`,
            }}
          />
        </>
      ) : null}
      <div className="glass-card guide-callout" style={calloutStyle}>
        <p className="eyebrow">features_guide</p>
        <h3>{currentStep.title}</h3>
        <p className="body-copy">{currentStep.description}</p>
        <div className="guide-actions">
          <button className="secondary-button" type="button" onClick={onSkip}>
            Skip guide
          </button>
          <button
            className="primary-button"
            type="button"
            onClick={() => {
              if (stepIndex >= steps.length - 1) {
                onComplete();
                return;
              }
              setStepIndex((value) => value + 1);
            }}
          >
            {stepIndex >= steps.length - 1 ? 'Finish guide' : 'Next'}
          </button>
        </div>
      </div>
    </div>
  );
}
