"use client";

import { useState, useEffect, useCallback } from "react";

const STORAGE_KEY = "greenlight_storyboard_tutorial_seen";

interface TutorialStep {
  target: string; // data-tutorial attribute value
  title: string;
  message: string;
}

const STEPS: TutorialStep[] = [
  {
    target: "timeline",
    title: "Timeline",
    message:
      "This is your timeline. Each card represents a frame in your storyboard. Click any frame to select it.",
  },
  {
    target: "image-viewer",
    title: "Image Viewer",
    message:
      "Selected frames appear here. You can generate images, regenerate them, or generate video from this panel.",
  },
  {
    target: "prompt-editor",
    title: "Prompt Editor",
    message:
      "Edit your prompts here \u2014 image prompt, video prompt, sound, and dialogue. Changes save when you click away.",
  },
  {
    target: "toolbar",
    title: "Toolbar",
    message:
      "Use Generate All to create images for every frame at once. You can also generate all videos with a concurrency limit of 5.",
  },
  {
    target: "playback-controls",
    title: "Playback",
    message:
      "Use playback controls to preview your storyboard. Loop a single clip or play through the entire timeline.",
  },
];

/**
 * Returns { top, left, width, height } for the target element, or null if not found.
 */
function getTargetRect(target: string): DOMRect | null {
  const el = document.querySelector(`[data-tutorial="${target}"]`);
  return el ? el.getBoundingClientRect() : null;
}

type Placement = "top" | "bottom" | "left" | "right";

function computePlacement(rect: DOMRect): Placement {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;

  // If the target is in the bottom third, place tooltip above
  if (cy > vh * 0.65) return "top";
  // If the target is in the top third, place below
  if (cy < vh * 0.35) return "bottom";
  // Otherwise go to whichever side has more room
  return cx < vw / 2 ? "right" : "left";
}

interface TooltipStyle {
  top?: string;
  left?: string;
  bottom?: string;
  right?: string;
  transform?: string;
}

function tooltipPosition(rect: DOMRect, placement: Placement): TooltipStyle {
  const GAP = 14;
  switch (placement) {
    case "top":
      return {
        bottom: `${window.innerHeight - rect.top + GAP}px`,
        left: `${rect.left + rect.width / 2}px`,
        transform: "translateX(-50%)",
      };
    case "bottom":
      return {
        top: `${rect.bottom + GAP}px`,
        left: `${rect.left + rect.width / 2}px`,
        transform: "translateX(-50%)",
      };
    case "left":
      return {
        top: `${rect.top + rect.height / 2}px`,
        right: `${window.innerWidth - rect.left + GAP}px`,
        transform: "translateY(-50%)",
      };
    case "right":
      return {
        top: `${rect.top + rect.height / 2}px`,
        left: `${rect.right + GAP}px`,
        transform: "translateY(-50%)",
      };
  }
}

export function StoryboardTutorial() {
  const [visible, setVisible] = useState(false);
  const [step, setStep] = useState(0);
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null);
  const [animating, setAnimating] = useState(false);

  // Check localStorage on mount
  useEffect(() => {
    try {
      if (localStorage.getItem(STORAGE_KEY) !== "true") {
        // Small delay so the lucidboard DOM is rendered
        const timer = setTimeout(() => setVisible(true), 600);
        return () => clearTimeout(timer);
      }
    } catch {
      // localStorage unavailable — skip tutorial
    }
  }, []);

  // Update target rect when step changes or on resize
  const syncRect = useCallback(() => {
    if (!visible) return;
    const rect = getTargetRect(STEPS[step].target);
    setTargetRect(rect);
  }, [visible, step]);

  useEffect(() => {
    syncRect();
    window.addEventListener("resize", syncRect);
    window.addEventListener("scroll", syncRect, true);
    return () => {
      window.removeEventListener("resize", syncRect);
      window.removeEventListener("scroll", syncRect, true);
    };
  }, [syncRect]);

  const dismiss = useCallback(() => {
    setAnimating(true);
    setTimeout(() => {
      setVisible(false);
      try {
        localStorage.setItem(STORAGE_KEY, "true");
      } catch {
        // ignore
      }
    }, 200);
  }, []);

  const next = useCallback(() => {
    if (step < STEPS.length - 1) {
      setStep((s) => s + 1);
    } else {
      dismiss();
    }
  }, [step, dismiss]);

  const prev = useCallback(() => {
    if (step > 0) setStep((s) => s - 1);
  }, [step]);

  if (!visible) return null;

  const currentStep = STEPS[step];
  const placement = targetRect ? computePlacement(targetRect) : "bottom";
  const tipStyle = targetRect ? tooltipPosition(targetRect, placement) : { top: "50%", left: "50%", transform: "translate(-50%, -50%)" };

  // Highlight cutout: inset by 2px for a subtle border effect
  const PAD = 6;
  const cutout = targetRect
    ? {
        x: targetRect.left - PAD,
        y: targetRect.top - PAD,
        w: targetRect.width + PAD * 2,
        h: targetRect.height + PAD * 2,
        rx: 10,
      }
    : null;

  return (
    <div
      className={`fixed inset-0 z-[9999] transition-opacity duration-200 ${animating ? "opacity-0" : "opacity-100"}`}
      style={{ pointerEvents: "auto" }}
    >
      {/* Overlay with cutout */}
      <svg className="absolute inset-0 w-full h-full" style={{ pointerEvents: "none" }}>
        <defs>
          <mask id="tutorial-mask">
            <rect x="0" y="0" width="100%" height="100%" fill="white" />
            {cutout && (
              <rect
                x={cutout.x}
                y={cutout.y}
                width={cutout.w}
                height={cutout.h}
                rx={cutout.rx}
                fill="black"
              />
            )}
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width="100%"
          height="100%"
          fill="rgba(0,0,0,0.65)"
          mask="url(#tutorial-mask)"
          style={{ pointerEvents: "auto" }}
          onClick={dismiss}
        />
      </svg>

      {/* Highlight ring around target */}
      {cutout && (
        <div
          className="absolute rounded-[10px] pointer-events-none"
          style={{
            left: cutout.x,
            top: cutout.y,
            width: cutout.w,
            height: cutout.h,
            boxShadow: "0 0 0 2px #39FF14, 0 0 20px rgba(57,255,20,0.25)",
          }}
        />
      )}

      {/* Tooltip card */}
      <div
        className="fixed z-[10000] max-w-xs"
        style={tipStyle}
        key={step}
      >
        <div className="bg-zinc-900 border border-zinc-700 rounded-xl shadow-2xl p-4 space-y-3 animate-tutorial-enter">
          {/* Step indicator */}
          <div className="flex items-center justify-between">
            <span
              className="text-[11px] font-bold uppercase tracking-wider"
              style={{ color: "#39FF14" }}
            >
              {currentStep.title}
            </span>
            <span className="text-[11px] text-zinc-500 font-mono">
              {step + 1}/{STEPS.length}
            </span>
          </div>

          {/* Message */}
          <p className="text-sm text-zinc-300 leading-relaxed">
            {currentStep.message}
          </p>

          {/* Step dots */}
          <div className="flex items-center justify-center gap-1.5 pt-1">
            {STEPS.map((_, i) => (
              <div
                key={i}
                className="h-1.5 rounded-full transition-all duration-200"
                style={{
                  width: i === step ? 18 : 6,
                  backgroundColor: i === step ? "#39FF14" : "#3f3f46",
                }}
              />
            ))}
          </div>

          {/* Buttons */}
          <div className="flex items-center justify-between pt-1">
            <button
              onClick={dismiss}
              className="text-xs text-zinc-500 hover:text-zinc-300 transition-colors"
            >
              Skip
            </button>
            <div className="flex items-center gap-2">
              {step > 0 && (
                <button
                  onClick={prev}
                  className="px-3 py-1.5 text-xs rounded-lg bg-zinc-800 text-zinc-300 hover:bg-zinc-700 transition-colors"
                >
                  Back
                </button>
              )}
              <button
                onClick={next}
                className="px-4 py-1.5 text-xs font-medium rounded-lg transition-colors text-black"
                style={{ backgroundColor: "#39FF14" }}
              >
                {step === STEPS.length - 1 ? "Done" : "Next"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
