"use client";

import { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Plus,
  Sparkles,
  Eye,
  EyeOff,
  ArrowUp,
  ArrowDown,
  Minus,
  X,
  Edit3,
  ChevronUp,
  ChevronDown
} from "lucide-react";
import clsx from "clsx";
import { useAppStore, NarrativeScope } from "@/lib/store";
import { narrativeApi } from "@/lib/api";

interface NarrativeViewProps {
  projectId: string;
}

// Types for narrative data
interface NarrativeArc {
  id: string;
  name: string;
  type: "main_arc" | "subplot" | "character_arc";
  color: string;
  description: string;
  status: "active" | "resolved" | "abandoned";
  characters: string[];
}

interface PlotPointArcData {
  tension: number;
  direction: "rising" | "falling" | "plateau";
  category: "mortal" | "social" | "psychological" | "resource" | "mystery" | "stakes";
}

interface PlotPoint {
  id: string;
  label: string;
  temporal: string;
  title?: string;
  description?: string;
  status?: "confirmed" | "inferred" | "conflict";
  characters?: string[];
  location?: string | null;
  arcs: Record<string, PlotPointArcData>;
  relief?: { flavor: string; cost: string };
}

// Mock data aligned with project_execution.md schemas
const NARRATIVE_ARCS: NarrativeArc[] = [
  {
    id: "arc_main_redemption",
    name: "Redemption",
    type: "main_arc",
    color: "#3b82f6",
    description: "The protagonist's journey to recover their past and find redemption",
    status: "active",
    characters: ["c1", "c2", "c3"],
  },
  {
    id: "arc_sub_identity",
    name: "Identity Crisis",
    type: "subplot",
    color: "#ec4899",
    description: "The question of who we are without our memories",
    status: "active",
    characters: ["c1"],
  },
  {
    id: "arc_char_kael",
    name: "Kael's Atonement",
    type: "character_arc",
    color: "#10b981",
    description: "Kael seeks to make amends for past mistakes",
    status: "active",
    characters: ["c2"],
  },
  {
    id: "arc_sub_betrayal",
    name: "Trust & Betrayal",
    type: "subplot",
    color: "#f59e0b",
    description: "Alliances tested and broken",
    status: "active",
    characters: ["c1", "c2"],
  },
];

const PLOT_POINTS: Record<NarrativeScope, PlotPoint[]> = {
  series: [
    { id: "pp_s1", label: "Season 1", temporal: "S1", arcs: { arc_main_redemption: { tension: 4, direction: "rising", category: "mystery" }, arc_sub_identity: { tension: 3, direction: "rising", category: "psychological" } } },
    { id: "pp_s2", label: "Season 2", temporal: "S2", arcs: { arc_main_redemption: { tension: 7, direction: "rising", category: "stakes" }, arc_sub_identity: { tension: 6, direction: "plateau", category: "psychological" } } },
    { id: "pp_s3", label: "Season 3", temporal: "S3", arcs: { arc_main_redemption: { tension: 9, direction: "rising", category: "mortal" }, arc_sub_identity: { tension: 8, direction: "rising", category: "psychological" } } },
  ],
  season: [
    { id: "pp_e1", label: "Ep 1", temporal: "S1E1", arcs: { arc_main_redemption: { tension: 2, direction: "rising", category: "mystery" } } },
    { id: "pp_e2", label: "Ep 2", temporal: "S1E2", arcs: { arc_main_redemption: { tension: 3, direction: "rising", category: "mystery" } } },
    { id: "pp_e3", label: "Ep 3", temporal: "S1E3", arcs: { arc_main_redemption: { tension: 5, direction: "rising", category: "social" } } },
    { id: "pp_e4", label: "Ep 4", temporal: "S1E4", arcs: { arc_main_redemption: { tension: 4, direction: "falling", category: "mystery" } } },
    { id: "pp_e5", label: "Ep 5", temporal: "S1E5", arcs: { arc_main_redemption: { tension: 7, direction: "rising", category: "stakes" } } },
    { id: "pp_e6", label: "Ep 6", temporal: "S1E6", arcs: { arc_main_redemption: { tension: 9, direction: "rising", category: "mortal" } } },
  ],
  episode: [
    { id: "pp_b1", label: "Beat 1", temporal: "S1E1B1", title: "The Awakening", description: "Protagonist wakes up with a memory that isn't theirs.", status: "confirmed", characters: ["c1"], location: "l2", arcs: { arc_main_redemption: { tension: 2, direction: "rising", category: "mystery" }, arc_sub_identity: { tension: 3, direction: "rising", category: "psychological" } } },
    { id: "pp_b2", label: "Beat 2", temporal: "S1E1B2", title: "First Heist", description: "Protagonist infiltrates the Memory Bank. Meets ally.", status: "confirmed", characters: ["c1", "c2"], location: "l1", arcs: { arc_main_redemption: { tension: 6, direction: "rising", category: "stakes" }, arc_char_kael: { tension: 4, direction: "rising", category: "social" } } },
    { id: "pp_b3", label: "Beat 3", temporal: "S1E1B3", title: "The Betrayal", description: "Ally reveals they work for the antagonist. The heist goes wrong.", status: "inferred", characters: ["c1", "c2", "c3"], location: "l1", arcs: { arc_main_redemption: { tension: 9, direction: "rising", category: "mortal" }, arc_sub_betrayal: { tension: 8, direction: "rising", category: "social" } } },
    { id: "pp_b4", label: "Beat 4", temporal: "S1E1B4", title: "The Fall", description: "Protagonist escapes into the under-city, wounded.", status: "confirmed", characters: ["c1"], location: "l2", arcs: { arc_main_redemption: { tension: 4, direction: "falling", category: "resource" } }, relief: { flavor: "hollow", cost: "costly" } },
    { id: "pp_b5", label: "Beat 5", temporal: "S1E1B5", title: "New Alliance", description: "Old friends in the slums offer shelter.", status: "conflict", characters: ["c1"], location: "l2", arcs: { arc_main_redemption: { tension: 3, direction: "falling", category: "social" } }, relief: { flavor: "relief", cost: "fair" } },
    { id: "pp_b6", label: "Beat 6", temporal: "S1E1B6", title: "Antagonist's Ultimatum", description: "Antagonist broadcasts a threat to the entire sector.", status: "inferred", characters: ["c1", "c3"], location: null, arcs: { arc_main_redemption: { tension: 8, direction: "rising", category: "stakes" } } },
    { id: "pp_b7", label: "Beat 7", temporal: "S1E1B7", title: "The Counter-Plan", description: "Protagonist formulates a plan to hack the central core.", status: "confirmed", characters: ["c1", "c2"], location: "l2", arcs: { arc_main_redemption: { tension: 5, direction: "plateau", category: "resource" } } },
  ],
};

export function NarrativeView({ projectId }: NarrativeViewProps) {
  const [selectedArc, setSelectedArc] = useState<string | null>(null);
  const [showEmpty, setShowEmpty] = useState(true); // Toggle for demo

  // In real implementation, fetch from API
  const arcs = showEmpty ? [] : mockArcs;
  const plotPoints = showEmpty ? [] : mockPlotPoints;

  const hasContent = arcs.length > 0 || plotPoints.length > 0;

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Narrative Outline</h1>
            <p className="text-muted-foreground">
              Structure your plot and story arcs
            </p>
          </div>
          <div className="flex gap-2">
            <button className="btn btn-secondary">
              <Plus size={16} />
              Add Plot Point
            </button>
            <button className="btn btn-primary">
              <Sparkles size={16} />
              Generate Structure
            </button>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {!hasContent ? (
          <div className="p-6">
            <div className="panel p-12 text-center">
              <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
                <GitBranch size={32} className="text-muted-foreground" />
              </div>
              <h3 className="text-lg font-medium mb-2">No narrative structure yet</h3>
              <p className="text-muted-foreground mb-6 max-w-md mx-auto">
                Create your story structure with plot points, arcs, and tension curves.
                AI can help generate an initial structure from your World Bible.
              </p>
              <div className="flex gap-3 justify-center">
                <button className="btn btn-secondary" onClick={() => setShowEmpty(false)}>
                  <Plus size={16} />
                  Start Manually
                </button>
                <button className="btn btn-primary">
                  <Sparkles size={16} />
                  Generate from World Bible
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex h-full">
            {/* Arcs Sidebar */}
            <div className="w-64 border-r border-border p-4">
              <h3 className="text-sm font-semibold text-muted-foreground mb-3">STORY ARCS</h3>
              <div className="space-y-2">
                {arcs.map((arc) => (
                  <button
                    key={arc.id}
                    onClick={() => setSelectedArc(arc.id)}
                    className={clsx(
                      "w-full text-left p-3 rounded-lg transition-colors",
                      selectedArc === arc.id
                        ? "bg-accent/20 border border-accent"
                        : "hover:bg-muted"
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <GitBranch size={16} className={arc.type === "main" ? "text-accent" : ""} />
                      <span className="font-medium">{arc.name}</span>
                    </div>
                    <span className="text-xs text-muted-foreground capitalize">{arc.status}</span>
                  </button>
                ))}
                <button className="w-full p-3 border border-dashed border-border rounded-lg text-muted-foreground hover:border-accent hover:text-accent transition-colors">
                  <Plus size={16} className="inline mr-2" />
                  Add Arc
                </button>
              </div>
            </div>

            {/* Timeline */}
            <div className="flex-1 p-6">
              <h3 className="text-sm font-semibold text-muted-foreground mb-4">PLOT TIMELINE</h3>
              <div className="relative">
                {/* Timeline line */}
                <div className="absolute left-4 top-0 bottom-0 w-0.5 bg-border" />

                {/* Plot points */}
                <div className="space-y-4">
                  {plotPoints.map((point, index) => (
                    <div key={point.id} className="relative flex items-start gap-4 pl-10">
                      {/* Timeline dot */}
                      <div className={clsx(
                        "absolute left-2 w-5 h-5 rounded-full border-2 border-background",
                        plotTypeColors[point.type] || "bg-gray-500"
                      )} />

                      {/* Content */}
                      <div className="panel p-4 flex-1 hover:border-accent transition-colors cursor-pointer">
                        <div className="flex items-center justify-between mb-2">
                          <h4 className="font-semibold">{point.title}</h4>
                          <span className="text-xs text-muted-foreground capitalize">
                            {point.type.replace("_", " ")}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs text-muted-foreground">Tension:</span>
                          <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                            <div
                              className="h-full bg-accent"
                              style={{ width: `${point.tension * 100}%` }}
                            />
                          </div>
                          <span className="text-xs">{Math.round(point.tension * 100)}%</span>
                        </div>
                      </div>
                    </div>
                  ))}

                  {/* Add plot point button */}
                  <div className="relative flex items-start gap-4 pl-10">
                    <div className="absolute left-2 w-5 h-5 rounded-full border-2 border-dashed border-muted-foreground" />
                    <button className="panel p-4 flex-1 border-dashed text-muted-foreground hover:border-accent hover:text-accent transition-colors">
                      <Plus size={16} className="inline mr-2" />
                      Add Plot Point
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

