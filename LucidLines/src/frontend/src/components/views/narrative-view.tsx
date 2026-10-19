"use client";

import { useState } from "react";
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
  ChevronDown,
  GitBranch,
  PlayCircle,
} from "lucide-react";
import clsx from "clsx";
import { useAppStore, NarrativeScope } from "@/lib/store";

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

// Mock characters for display
const CHARACTERS = [
  { id: "c1", name: "Elara", color: "#8b5cf6" },
  { id: "c2", name: "Kael", color: "#10b981" },
  { id: "c3", name: "Vex", color: "#ef4444" },
];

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

// Tension direction indicator component
function TensionDirection({ direction }: { direction: string }) {
  if (direction === "rising") return <ArrowUp size={12} className="text-red-400" />;
  if (direction === "falling") return <ArrowDown size={12} className="text-blue-400" />;
  return <Minus size={12} className="text-muted-foreground" />;
}

// Status border color helper
function getStatusBorderColor(status?: string): string {
  switch (status) {
    case "confirmed": return "#10b981";
    case "inferred": return "#f59e0b";
    case "conflict": return "#ef4444";
    default: return "#6b7280";
  }
}

export function NarrativeView({ projectId }: NarrativeViewProps) {
  const [selectedPoint, setSelectedPoint] = useState<PlotPoint | null>(null);
  const [showEmpty, setShowEmpty] = useState(false);

  // Get state from store
  const narrativeScope = useAppStore((state) => state.narrativeScope);
  const setNarrativeScope = useAppStore((state) => state.setNarrativeScope);
  const selectedArcs = useAppStore((state) => state.selectedArcs);
  const toggleArc = useAppStore((state) => state.toggleArc);
  const highlightedArc = useAppStore((state) => state.highlightedArc);
  const setHighlightedArc = useAppStore((state) => state.setHighlightedArc);

  // Initialize selected arcs if empty
  useState(() => {
    if (selectedArcs.length === 0) {
      NARRATIVE_ARCS.forEach(arc => toggleArc(arc.id));
    }
  });

  const data = PLOT_POINTS[narrativeScope] || [];
  const hasContent = !showEmpty && data.length > 0;

  // Graph dimensions
  const width = 1000;
  const height = 400;
  const padding = 60;
  const tensionMax = 10;

  // Calculate points for each arc
  const getArcPoints = (arcId: string) => {
    return data.map((item, index) => {
      const x = padding + (index / Math.max(data.length - 1, 1)) * (width - padding * 2);
      const arcData = item.arcs?.[arcId];
      if (!arcData) return null;
      const y = height - (padding + (arcData.tension / tensionMax) * (height - padding * 2));
      return { x, y, ...item, arcData, arcId };
    }).filter(Boolean);
  };

  // Group arcs by type
  const arcsByType = {
    main_arc: NARRATIVE_ARCS.filter(a => a.type === "main_arc"),
    subplot: NARRATIVE_ARCS.filter(a => a.type === "subplot"),
    character_arc: NARRATIVE_ARCS.filter(a => a.type === "character_arc"),
  };

  return (
    <div className="h-full flex flex-col bg-background">
      {/* Header with scope selector */}
      <div className="p-4 border-b border-border flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-light">
            <span className="text-accent">Lucid Lines</span>
            <span className="text-muted-foreground mx-2">/</span>
            <span className="capitalize">{narrativeScope} View</span>
          </h2>
          <span className="text-xs text-muted-foreground px-2 py-0.5 border border-border rounded bg-muted">
            Tension 1-10
          </span>
        </div>
        <div className="flex items-center gap-2">
          {/* Scope Selector */}
          <div className="flex bg-muted rounded-lg p-1 mr-4">
            {(["series", "season", "episode"] as NarrativeScope[]).map((s) => (
              <button
                key={s}
                onClick={() => setNarrativeScope(s)}
                className={clsx(
                  "px-3 py-1.5 rounded-md text-xs font-medium uppercase transition-all",
                  narrativeScope === s
                    ? "bg-accent text-white shadow"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {s}
              </button>
            ))}
          </div>
          <button className="btn btn-secondary text-sm">
            <Plus size={14} />
            Add Plot Point
          </button>
        </div>
      </div>

      {!hasContent ? (
        <div className="flex-1 flex items-center justify-center p-6">
          <div className="panel p-12 text-center max-w-md">
            <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
              <Activity size={32} className="text-muted-foreground" />
            </div>
            <h3 className="text-lg font-medium mb-2">No narrative structure yet</h3>
            <p className="text-muted-foreground mb-6">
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
        <div className="flex-1 flex overflow-hidden">
          {/* Left Sidebar - Arc Selector */}
          <div className="w-64 border-r border-border p-4 overflow-y-auto shrink-0">
            <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider mb-4">
              Narrative Lines
            </h3>

            {/* Main Arcs */}
            <div className="mb-4">
              <div className="text-[10px] text-muted-foreground uppercase font-bold mb-2">Main Arcs</div>
              {arcsByType.main_arc.map(arc => {
                const isSelected = selectedArcs.includes(arc.id);
                const isHighlighted = highlightedArc === arc.id;
                return (
                  <div
                    key={arc.id}
                    className={clsx(
                      "flex items-center gap-2 p-2 rounded-lg cursor-pointer transition-all mb-1",
                      isHighlighted ? "bg-muted" : isSelected ? "bg-muted/50" : "hover:bg-muted/30"
                    )}
                  >
                    <button onClick={() => toggleArc(arc.id)}>
                      {isSelected ? <Eye size={14} className="text-foreground" /> : <EyeOff size={14} className="text-muted-foreground" />}
                    </button>
                    <div className="w-3 h-3 rounded-full" style={{ backgroundColor: arc.color }} />
                    <span
                      className={clsx("text-xs flex-1", isHighlighted ? "text-foreground font-bold" : isSelected ? "text-foreground" : "text-muted-foreground")}
                      onClick={() => setHighlightedArc(isHighlighted ? null : arc.id)}
                    >
                      {arc.name}
                    </span>
                  </div>
                );
              })}
            </div>

            {/* Subplots */}
            <div className="mb-4">
              <div className="text-[10px] text-muted-foreground uppercase font-bold mb-2">Subplots</div>
              {arcsByType.subplot.map(arc => {
                const isSelected = selectedArcs.includes(arc.id);
                const isHighlighted = highlightedArc === arc.id;
                return (
                  <div
                    key={arc.id}
                    className={clsx(
                      "flex items-center gap-2 p-2 rounded-lg cursor-pointer transition-all mb-1",
                      isHighlighted ? "bg-muted" : isSelected ? "bg-muted/50" : "hover:bg-muted/30"
                    )}
                  >
                    <button onClick={() => toggleArc(arc.id)}>
                      {isSelected ? <Eye size={14} /> : <EyeOff size={14} className="text-muted-foreground" />}
                    </button>
                    <div className="w-3 h-3 rounded-full" style={{ backgroundColor: arc.color }} />
                    <span
                      className={clsx("text-xs flex-1", isHighlighted ? "font-bold" : isSelected ? "" : "text-muted-foreground")}
                      onClick={() => setHighlightedArc(isHighlighted ? null : arc.id)}
                    >
                      {arc.name}
                    </span>
                  </div>
                );
              })}
            </div>

            {/* Character Arcs */}
            <div className="mb-4">
              <div className="text-[10px] text-muted-foreground uppercase font-bold mb-2">Character Arcs</div>
              {arcsByType.character_arc.map(arc => {
                const isSelected = selectedArcs.includes(arc.id);
                const isHighlighted = highlightedArc === arc.id;
                return (
                  <div
                    key={arc.id}
                    className={clsx(
                      "flex items-center gap-2 p-2 rounded-lg cursor-pointer transition-all mb-1",
                      isHighlighted ? "bg-muted" : isSelected ? "bg-muted/50" : "hover:bg-muted/30"
                    )}
                  >
                    <button onClick={() => toggleArc(arc.id)}>
                      {isSelected ? <Eye size={14} /> : <EyeOff size={14} className="text-muted-foreground" />}
                    </button>
                    <div className="w-3 h-3 rounded-full" style={{ backgroundColor: arc.color }} />
                    <span
                      className={clsx("text-xs flex-1", isHighlighted ? "font-bold" : isSelected ? "" : "text-muted-foreground")}
                      onClick={() => setHighlightedArc(isHighlighted ? null : arc.id)}
                    >
                      {arc.name}
                    </span>
                  </div>
                );
              })}
            </div>

            <button className="w-full flex items-center gap-2 p-2 rounded-lg text-muted-foreground hover:text-accent hover:bg-muted/50 transition-colors">
              <Plus size={14} />
              <span className="text-xs">Add Arc</span>
            </button>
          </div>

          {/* Main Graph Area */}
          <div className="flex-1 flex flex-col overflow-hidden">
            <div className="flex-1 p-8 overflow-x-auto overflow-y-hidden flex items-center justify-center">
              <div className="relative" style={{ width: "100%", maxWidth: "1000px", height: "400px" }}>
                {/* Background Grid */}
                <div className="absolute inset-0 border border-border rounded-lg bg-panel-bg">
                  <div className="absolute left-4 top-4 text-[10px] font-mono text-muted-foreground">10</div>
                  <div className="absolute left-4 bottom-4 text-[10px] font-mono text-muted-foreground">1</div>
                  {[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9].map(p => (
                    <div key={p} className="absolute w-full h-px bg-border/30" style={{ top: `${p * 100}%` }} />
                  ))}
                </div>

                {/* SVG Graph */}
                <svg className="absolute inset-0 w-full h-full overflow-visible" preserveAspectRatio="none" viewBox={`0 0 ${width} ${height}`}>
                  {/* Render each selected arc */}
                  {NARRATIVE_ARCS.map(arc => {
                    if (!selectedArcs.includes(arc.id)) return null;
                    const points = getArcPoints(arc.id);
                    if (points.length === 0) return null;

                    const isHighlighted = highlightedArc === arc.id;
                    const opacity = highlightedArc ? (isHighlighted ? 1 : 0.2) : 0.8;
                    const strokeWidth = isHighlighted ? 4 : 2;
                    const path = points.map((p: any, i: number) => (i === 0 ? `M ${p.x} ${p.y}` : `L ${p.x} ${p.y}`)).join(" ");

                    return (
                      <g key={arc.id}>
                        <path d={path} fill="none" stroke={arc.color} strokeWidth={strokeWidth} strokeOpacity={opacity} strokeLinecap="round" />
                        {points.map((p: any, i: number) => {
                          const borderColor = p.status ? getStatusBorderColor(p.status) : arc.color;
                          return (
                            <g key={i}>
                              <circle cx={p.x} cy={p.y} r={isHighlighted ? 8 : 6} fill="none" stroke={borderColor} strokeWidth={2} strokeOpacity={opacity} />
                              <circle
                                cx={p.x}
                                cy={p.y}
                                r={isHighlighted ? 5 : 4}
                                fill={arc.color}
                                fillOpacity={opacity}
                                className="cursor-pointer"
                                onClick={() => setSelectedPoint(p)}
                              />
                            </g>
                          );
                        })}
                      </g>
                    );
                  })}

                  {/* X-Axis Labels */}
                  {data.map((item, i) => {
                    const x = padding + (i / Math.max(data.length - 1, 1)) * (width - padding * 2);
                    return (
                      <g key={i}>
                        <line x1={x} y1={padding} x2={x} y2={height - padding} stroke="currentColor" strokeWidth="1" strokeDasharray="4" opacity="0.1" />
                        <text x={x} y={height - 20} textAnchor="middle" fill="currentColor" fontSize="10" fontFamily="monospace" className="uppercase font-bold" opacity="0.5">
                          {item.label}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            </div>

            {/* Bottom Legend */}
            <div className="p-4 border-t border-border flex items-center gap-6 flex-wrap shrink-0">
              <div className="text-xs text-muted-foreground uppercase font-bold">Visible Arcs:</div>
              {NARRATIVE_ARCS.filter(a => selectedArcs.includes(a.id)).map(arc => (
                <div key={arc.id} className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full" style={{ backgroundColor: arc.color }} />
                  <span className={clsx("text-xs", highlightedArc === arc.id ? "font-bold" : "text-muted-foreground")}>
                    {arc.name}
                  </span>
                </div>
              ))}
              <div className="ml-auto flex items-center gap-4 text-[10px] text-muted-foreground">
                <div className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-green-500" /> Confirmed</div>
                <div className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-amber-500" /> Inferred</div>
                <div className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-red-500" /> Conflict</div>
              </div>
            </div>

            {/* Selected Point Detail Panel */}
            {selectedPoint && (
              <div className="h-64 border-t border-border bg-panel-bg p-6 shrink-0">
                <div className="flex gap-6 h-full">
                  <div className="w-48 h-full bg-muted rounded-lg flex items-center justify-center shrink-0">
                    <PlayCircle size={32} className="text-muted-foreground" />
                  </div>
                  <div className="flex-1 overflow-y-auto">
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-3">
                        <h3 className="text-xl font-bold">{selectedPoint.title || selectedPoint.label}</h3>
                        <span className="text-xs text-muted-foreground font-mono">{selectedPoint.temporal}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <button className="btn btn-secondary text-xs py-1">
                          <Edit3 size={12} /> Edit
                        </button>
                        <button onClick={() => setSelectedPoint(null)} className="text-muted-foreground hover:text-foreground">
                          <X size={20} />
                        </button>
                      </div>
                    </div>
                    <p className="text-muted-foreground mb-4">{selectedPoint.description || "No description available."}</p>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      <div className="bg-muted/50 border border-border p-3 rounded-lg">
                        <div className="text-[10px] text-muted-foreground uppercase mb-1">Tension</div>
                        <div className="flex items-center gap-2">
                          <span className="text-2xl font-mono">{selectedPoint.arcData?.tension || "-"}</span>
                          <TensionDirection direction={selectedPoint.arcData?.direction || "plateau"} />
                        </div>
                      </div>
                      <div className="bg-muted/50 border border-border p-3 rounded-lg">
                        <div className="text-[10px] text-muted-foreground uppercase mb-1">Category</div>
                        <span className="text-sm text-accent capitalize">{selectedPoint.arcData?.category || "-"}</span>
                      </div>
                      <div className="bg-muted/50 border border-border p-3 rounded-lg">
                        <div className="text-[10px] text-muted-foreground uppercase mb-1">Characters</div>
                        <div className="flex gap-1">
                          {(selectedPoint.characters || []).map((cId: string) => {
                            const char = CHARACTERS.find(c => c.id === cId);
                            return char ? (
                              <div key={cId} className="w-6 h-6 rounded-full text-[10px] flex items-center justify-center" style={{ backgroundColor: char.color + "40", color: char.color }}>
                                {char.name[0]}
                              </div>
                            ) : null;
                          })}
                        </div>
                      </div>
                      {selectedPoint.relief && (
                        <div className="bg-muted/50 border border-border p-3 rounded-lg">
                          <div className="text-[10px] text-muted-foreground uppercase mb-1">Relief</div>
                          <span className="text-sm text-green-400 capitalize">{selectedPoint.relief.flavor}</span>
                          <span className="text-[10px] text-muted-foreground ml-1">({selectedPoint.relief.cost})</span>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

