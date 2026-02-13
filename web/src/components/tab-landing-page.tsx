"use client";

import { useAppStore } from "@/lib/store";
import {
  PenLine,
  Scissors,
  Download,
  Upload,
  Globe,
  Clapperboard,
  ArrowRight,
  Sparkles,
  FileText,
  Check,
  Lock,
} from "lucide-react";

interface TabConfig {
  title: string;
  icon: React.ElementType;
  headline: string;
  description: string;
  gradient: string;
  iconBg: string;
  steps: Array<{
    label: string;
    done: boolean;
    current: boolean;
  }>;
  cta?: {
    label: string;
    action: () => void;
    disabled?: boolean;
    disabledReason?: string;
  };
  comingSoon?: boolean;
}

export function TabLandingPage({ tab }: { tab: "write" | "edit" | "export" }) {
  const {
    currentProject,
    setWorkspaceMode,
    setEntityConfirmationOpen,
  } = useAppStore();

  const hasPitch = currentProject?.has_pitch ?? false;
  const hasWorld = currentProject?.has_world_config ?? false;
  const hasScript = currentProject?.has_script ?? false;
  const hasVisualScript = currentProject?.has_visual_script ?? false;
  const hasStoryboard = currentProject?.has_storyboard ?? false;

  const configs: Record<string, TabConfig> = {
    write: {
      title: "Write",
      icon: PenLine,
      headline: "This is where your story begins",
      description:
        "Paste or write your pitch, synopsis, or script. Greenlight will extract characters, locations, and props to build your world.",
      gradient: "from-blue-500/10 via-transparent to-transparent",
      iconBg: "bg-blue-500/15 text-blue-400",
      steps: [
        { label: "Ingest a pitch document", done: hasPitch, current: !hasPitch },
        { label: "Review extracted entities", done: hasWorld, current: hasPitch && !hasWorld },
        { label: "Refine your world bible", done: hasWorld, current: false },
      ],
      cta: !hasPitch
        ? {
            label: "Ingest a Pitch Document",
            action: () => {
              // Trigger ingestion modal via header — dispatch a custom event
              window.dispatchEvent(new CustomEvent("greenlight:open-ingestion"));
            },
          }
        : hasWorld
          ? {
              label: "View Your World",
              action: () => setWorkspaceMode("world"),
            }
          : undefined,
    },
    edit: {
      title: "Edit",
      icon: Scissors,
      headline: "Review and refine your production",
      description:
        "Once your storyboard is generated, you can review each frame, adjust prompts, and fine-tune the visual output here.",
      gradient: "from-orange-500/10 via-transparent to-transparent",
      iconBg: "bg-orange-500/15 text-orange-400",
      steps: [
        { label: "Ingest pitch document", done: hasPitch, current: !hasPitch },
        { label: "Build world bible", done: hasWorld, current: hasPitch && !hasWorld },
        { label: "Run production pipeline", done: hasStoryboard, current: hasWorld && !hasStoryboard },
        { label: "Edit & refine output", done: false, current: hasStoryboard },
      ],
      cta: !hasStoryboard
        ? {
            label: "Start Production First",
            action: () => setWorkspaceMode("produce"),
            disabled: !hasWorld,
            disabledReason: "Complete world building first",
          }
        : undefined,
      comingSoon: true,
    },
    export: {
      title: "Export",
      icon: Download,
      headline: "Package and download your deliverables",
      description:
        "Export your completed storyboard, animatic, or production package in various formats ready for your team.",
      gradient: "from-green-500/10 via-transparent to-transparent",
      iconBg: "bg-green-500/15 text-green-400",
      steps: [
        { label: "Ingest pitch document", done: hasPitch, current: !hasPitch },
        { label: "Build world bible", done: hasWorld, current: hasPitch && !hasWorld },
        { label: "Run production pipeline", done: hasStoryboard, current: hasWorld && !hasStoryboard },
        { label: "Generate storyboard frames", done: hasStoryboard, current: false },
        { label: "Export deliverables", done: false, current: hasStoryboard },
      ],
      cta: !hasStoryboard
        ? {
            label: "Complete Production First",
            action: () => setWorkspaceMode("produce"),
            disabled: !hasWorld,
            disabledReason: "Complete earlier pipeline stages first",
          }
        : undefined,
      comingSoon: true,
    },
  };

  const config = configs[tab];
  if (!config) return null;

  const Icon = config.icon;
  const completedSteps = config.steps.filter((s) => s.done).length;
  const totalSteps = config.steps.length;

  return (
    <div className="flex-1 flex items-center justify-center h-full">
      <div className="max-w-lg w-full mx-auto px-6 animate-view-fade-in">
        {/* Gradient background accent */}
        <div className={`absolute inset-0 bg-gradient-to-br ${config.gradient} pointer-events-none`} />

        <div className="relative space-y-6">
          {/* Icon + Title */}
          <div className="text-center space-y-3">
            <div className={`w-16 h-16 ${config.iconBg} rounded-2xl flex items-center justify-center mx-auto`}>
              <Icon className="h-8 w-8" />
            </div>
            <div>
              <h2 className="text-xl font-semibold">{config.title}</h2>
              <p className="text-muted-foreground mt-1">{config.headline}</p>
            </div>
          </div>

          {/* Description */}
          <p className="text-sm text-muted-foreground text-center leading-relaxed">
            {config.description}
          </p>

          {/* Progress Steps */}
          <div className="bg-card/50 border border-border rounded-lg overflow-hidden">
            <div className="px-4 py-2.5 border-b border-border bg-secondary/30 flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-primary" />
                Pipeline Progress
              </span>
              <span className="text-xs text-muted-foreground">
                {completedSteps}/{totalSteps}
              </span>
            </div>
            <div className="divide-y divide-border">
              {config.steps.map((step, i) => (
                <div
                  key={i}
                  className={`flex items-center gap-3 px-4 py-2.5 transition-colors ${
                    step.current ? "bg-primary/5" : ""
                  }`}
                >
                  {step.done ? (
                    <div className="w-5 h-5 rounded-full bg-green-500/20 flex items-center justify-center shrink-0">
                      <Check className="h-3 w-3 text-green-400" />
                    </div>
                  ) : step.current ? (
                    <div className="w-5 h-5 rounded-full bg-primary/20 flex items-center justify-center shrink-0 ring-2 ring-primary/30">
                      <ArrowRight className="h-3 w-3 text-primary" />
                    </div>
                  ) : (
                    <div className="w-5 h-5 rounded-full bg-secondary flex items-center justify-center shrink-0">
                      <Lock className="h-2.5 w-2.5 text-muted-foreground" />
                    </div>
                  )}
                  <span
                    className={`text-sm ${
                      step.done
                        ? "text-muted-foreground line-through"
                        : step.current
                          ? "text-foreground font-medium"
                          : "text-muted-foreground"
                    }`}
                  >
                    {step.label}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* CTA */}
          {config.cta && (
            <div className="text-center">
              <button
                onClick={config.cta.action}
                disabled={config.cta.disabled}
                className="inline-flex items-center gap-2 px-5 py-2.5 bg-primary hover:bg-primary/90 text-primary-foreground rounded-lg font-medium text-sm transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                title={config.cta.disabled ? config.cta.disabledReason : undefined}
              >
                {config.cta.label}
                <ArrowRight className="h-4 w-4" />
              </button>
              {config.cta.disabled && config.cta.disabledReason && (
                <p className="text-xs text-muted-foreground mt-2">{config.cta.disabledReason}</p>
              )}
            </div>
          )}

          {/* Coming Soon badge */}
          {config.comingSoon && (
            <div className="text-center">
              <span className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-secondary rounded-full text-xs text-muted-foreground">
                <Lock className="h-3 w-3" />
                Full functionality coming in a future sprint
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
