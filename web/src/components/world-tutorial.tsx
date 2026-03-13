"use client";

import { useState, useEffect } from "react";
import ReactDOM from "react-dom";
import { cn } from "@/lib/utils";
import { ArrowRight } from "lucide-react";

const STORAGE_KEY = "greenlight:world-tutorial-complete";
const PAD = 10;

interface TutorialStep {
  title: string;
  description: string;
  target: string;
  /** Which side of the target to place the tooltip: "right" | "top" | "left" */
  placement?: "right" | "top" | "left";
}

const STEPS: TutorialStep[] = [
  {
    title: "Entity cards",
    description:
      "Each entity has a reference image and dossier. Hover over the image to upload your own or regenerate it.",
    target: '[data-tutorial="entity-card"]',
    placement: "right",
  },
  {
    title: "Open Dossier",
    description:
      "Click 'Open Dossier' to see the full description and edit any field — appearance, psychology, locations, and more.",
    target: '[data-tutorial="open-dossier"]',
    placement: "right",
  },
  {
    title: "Generate All",
    description:
      "Use this button to generate reference images for all entities that don't have one yet.",
    target: '[data-tutorial="generate-all"]',
    placement: "top",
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

interface WorldTutorialProps {
  /** Pass the total number of entities loaded so we only show once data is present */
  entityCount: number;
}

export function WorldTutorial({ entityCount }: WorldTutorialProps) {
  const [step, setStep] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const [mounted, setMounted] = useState(false);
  const [dismissed, setDismissed] = useState(() => {
    if (typeof window === "undefined") return true;
    return localStorage.getItem(STORAGE_KEY) === "true";
  });

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (dismissed || entityCount === 0) return;
    const target = STEPS[step].target;
    const update = () =>
      requestAnimationFrame(() => setRect(queryRect(target)));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [step, dismissed, entityCount]);

  if (!mounted || dismissed || entityCount === 0) return null;

  const complete = () => {
    localStorage.setItem(STORAGE_KEY, "true");
    setDismissed(true);
  };

  const next = () => {
    if (step < STEPS.length - 1) setStep((s) => s + 1);
    else complete();
  };

  const current = STEPS[step];
  const isLast = step === STEPS.length - 1;
  const placement = current.placement ?? "right";

  // Spotlight geometry
  const sTop = rect ? rect.top - PAD : 0;
  const sLeft = rect ? rect.left - PAD : 0;
  const sW = rect ? rect.width + PAD * 2 : 0;
  const sH = rect ? rect.height + PAD * 2 : 0;

  // Tooltip position based on placement
  let tipStyle: React.CSSProperties = {};
  let arrowStyle: React.CSSProperties = {};
  let arrowClassName = "";

  if (rect) {
    if (placement === "right") {
      tipStyle = {
        top: rect.top + rect.height / 2,
        left: rect.left + rect.width + PAD + 18,
        transform: "translateY(-50%)",
      };
      arrowStyle = { top: "50%", left: -7, transform: "translateY(-50%) rotate(-45deg)" };
      arrowClassName = "absolute w-3 h-3 bg-card border-l border-t border-border";
    } else if (placement === "left") {
      tipStyle = {
        top: rect.top + rect.height / 2,
        right: window.innerWidth - rect.left + PAD + 18,
        transform: "translateY(-50%)",
      };
      arrowStyle = { top: "50%", right: -7, transform: "translateY(-50%) rotate(135deg)" };
      arrowClassName = "absolute w-3 h-3 bg-card border-l border-t border-border";
    } else {
      // top placement — tooltip above the target, centered
      tipStyle = {
        bottom: window.innerHeight - rect.top + PAD + 12,
        left: rect.left + rect.width / 2,
        transform: "translateX(-50%)",
      };
      arrowStyle = { bottom: -7, left: "50%", transform: "translateX(-50%) rotate(-135deg)" };
      arrowClassName = "absolute w-3 h-3 bg-card border-l border-t border-border";
    }
  }

  const portal = (
    <div className="fixed inset-0 z-[9999]" role="dialog" aria-modal="true">
      {/* Pointer-event capture layer */}
      <div className="absolute inset-0" />

      {/* Spotlight overlay */}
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

      {/* Tooltip card */}
      <div
        className="absolute z-[2] bg-card border border-border rounded-xl p-5 shadow-2xl w-72"
        style={tipStyle}
      >
        <div aria-hidden="true" className={arrowClassName} style={arrowStyle} />
        <TutorialStepContent
          current={current}
          step={step}
          total={STEPS.length}
          isLast={isLast}
          onNext={next}
          onSkip={complete}
        />
      </div>
    </div>
  );

  return ReactDOM.createPortal(portal, document.body);
}

interface TutorialStepContentProps {
  current: TutorialStep;
  step: number;
  total: number;
  isLast: boolean;
  onNext: () => void;
  onSkip: () => void;
}

function TutorialStepContent({
  current,
  step,
  total,
  isLast,
  onNext,
  onSkip,
}: TutorialStepContentProps) {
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
          Skip
        </button>
        <button
          onClick={onNext}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-primary text-primary-foreground text-sm font-medium rounded-md hover:bg-primary/90 transition-colors"
        >
          {isLast ? "Got it" : "Next"}
          {!isLast && <ArrowRight className="h-3.5 w-3.5" />}
        </button>
      </div>
    </div>
  );
}
