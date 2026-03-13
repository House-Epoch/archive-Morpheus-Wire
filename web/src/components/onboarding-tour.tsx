"use client";

import { useState, useEffect } from "react";
import ReactDOM from "react-dom";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import { ArrowRight } from "lucide-react";

const STORAGE_KEY = "greenlight:onboarding-complete";
const PAD = 10;

interface TourStep {
  title: string;
  description: string;
  target: string | null;
}

const STEPS: TourStep[] = [
  {
    title: "Welcome to Greenlight",
    description:
      "Turn any story into a visual production. Paste your pitch, build a world, and produce storyboards, comics, or video — all from one place.",
    target: null,
  },
  {
    title: "Create a project",
    description:
      "Start by naming your project and pasting your pitch. Greenlight extracts characters, locations, and props automatically and builds your world bible.",
    target: '[data-onboarding="project-header"]',
  },
  {
    title: "Explore your world",
    description:
      "Review and edit your world bible — characters, locations, props, and settings. Generate reference images to lock in the visual identity.",
    target: '[data-onboarding="world-tab"]',
  },
  {
    title: "Produce your vision",
    description:
      "Pick a format — Storyboard, Comic, or Video — and Greenlight stages prompts and generates frames. Edit and preview on the timeline.",
    target: '[data-onboarding="produce-tab"]',
  },
  {
    title: "Export and deliver",
    description:
      "Download your finished work as PNG, JPEG, WebP, PDF, or MP4. Ready for your team, your client, or the world.",
    target: '[data-onboarding="export-tab"]',
  },
];

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

function queryRect(selector: string): Rect | null {
  const el = document.querySelector(selector);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return { top: r.top, left: r.left, width: r.width, height: r.height };
}

export function OnboardingTour() {
  const setOnboardingComplete = useAppStore((s) => s.setOnboardingComplete);
  const [step, setStep] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    const target = STEPS[step].target;
    if (!target) {
      setRect(null);
      return;
    }
    const update = () =>
      requestAnimationFrame(() => setRect(queryRect(target)));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [step]);

  if (!mounted) return null;

  const complete = () => {
    localStorage.setItem(STORAGE_KEY, "true");
    setOnboardingComplete(true);
  };

  const next = () => {
    if (step < STEPS.length - 1) setStep((s) => s + 1);
    else complete();
  };

  const current = STEPS[step];
  const isLast = step === STEPS.length - 1;

  // Spotlight geometry
  const sTop = rect ? rect.top - PAD : 0;
  const sLeft = rect ? rect.left - PAD : 0;
  const sW = rect ? rect.width + PAD * 2 : 0;
  const sH = rect ? rect.height + PAD * 2 : 0;

  // Tooltip: to the right of the spotlight, vertically centered on target
  const tipTop = rect ? rect.top + rect.height / 2 : 0;
  const tipLeft = rect ? rect.left + rect.width + PAD + 18 : 0;

  const portal = (
    <div className="fixed inset-0 z-[9999]" role="dialog" aria-modal="true">
      {/* Pointer-event capture layer (blocks interaction with app behind) */}
      <div className="absolute inset-0" />

      {/* Overlay: either spotlight-via-box-shadow or flat dark fill */}
      {rect ? (
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            top: sTop,
            left: sLeft,
            width: sW,
            height: sH,
            borderRadius: 8,
            boxShadow: "0 0 0 100vmax rgba(0,0,0,0.78)",
            pointerEvents: "none",
            zIndex: 1,
          }}
        />
      ) : (
        <div
          aria-hidden="true"
          className="absolute inset-0"
          style={{ background: "rgba(0,0,0,0.78)", zIndex: 1 }}
        />
      )}

      {/* Card / tooltip */}
      {!rect ? (
        // Centered welcome card
        <div className="absolute inset-0 flex items-center justify-center z-[2]">
          <div className="bg-card border border-border rounded-xl p-8 max-w-sm w-full mx-4 shadow-2xl">
            <StepContent
              current={current}
              step={step}
              total={STEPS.length}
              isLast={isLast}
              onNext={next}
              onSkip={complete}
            />
          </div>
        </div>
      ) : (
        // Side tooltip positioned next to spotlight
        <div
          className="absolute z-[2] bg-card border border-border rounded-xl p-5 shadow-2xl w-72"
          style={{
            top: tipTop,
            left: tipLeft,
            transform: "translateY(-50%)",
          }}
        >
          {/* Arrow pointing left */}
          <div
            aria-hidden="true"
            className="absolute w-3 h-3 bg-card border-l border-t border-border"
            style={{
              top: "50%",
              left: -7,
              transform: "translateY(-50%) rotate(-45deg)",
            }}
          />
          <StepContent
            current={current}
            step={step}
            total={STEPS.length}
            isLast={isLast}
            onNext={next}
            onSkip={complete}
          />
        </div>
      )}
    </div>
  );

  return ReactDOM.createPortal(portal, document.body);
}

interface StepContentProps {
  current: TourStep;
  step: number;
  total: number;
  isLast: boolean;
  onNext: () => void;
  onSkip: () => void;
}

function StepContent({
  current,
  step,
  total,
  isLast,
  onNext,
  onSkip,
}: StepContentProps) {
  return (
    <div className="space-y-4">
      {/* Step dots */}
      <div className="flex items-center gap-1.5">
        {Array.from({ length: total }).map((_, i) => (
          <div
            key={i}
            className={cn(
              "h-1 rounded-full transition-all duration-300",
              i === step ? "w-4 bg-primary" : "w-1.5 bg-muted"
            )}
          />
        ))}
      </div>

      {/* Text */}
      <div>
        <h3 className="text-base font-semibold text-foreground mb-1.5">
          {current.title}
        </h3>
        <p className="text-sm text-muted-foreground leading-relaxed">
          {current.description}
        </p>
      </div>

      {/* Actions */}
      <div className="flex items-center justify-between">
        <button
          onClick={onSkip}
          className="text-xs text-muted-foreground hover:text-foreground transition-colors"
        >
          Skip tour
        </button>
        <button
          onClick={onNext}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-primary text-primary-foreground text-sm font-medium rounded-md hover:bg-primary/90 transition-colors"
        >
          {isLast ? "Get started" : "Next"}
          {!isLast && <ArrowRight className="h-3.5 w-3.5" />}
        </button>
      </div>
    </div>
  );
}
