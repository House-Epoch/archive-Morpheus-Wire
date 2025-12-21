"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projectApi, worldBibleApi } from "@/lib/api";
import { Users, MapPin, Shield, Package, Plus, Sparkles, Palette, Check } from "lucide-react";
import clsx from "clsx";
import { CharacterEditor } from "@/components/modals/character-editor";
import { PitchInput } from "@/components/modals/pitch-input";
import { useAppStore } from "@/lib/store";

interface WorldBibleViewProps {
  projectId: string;
}

type TabType = "characters" | "locations" | "factions" | "props" | "style";

const tabs: { id: TabType; label: string; icon: React.ReactNode }[] = [
  { id: "characters", label: "Characters", icon: <Users size={18} /> },
  { id: "locations", label: "Locations", icon: <MapPin size={18} /> },
  { id: "factions", label: "Factions", icon: <Shield size={18} /> },
  { id: "props", label: "Props", icon: <Package size={18} /> },
  { id: "style", label: "Style System", icon: <Palette size={18} /> },
];

// Style System options
const VISUAL_TYPES = [
  { id: "live_action", label: "Live Action", description: "Realistic cinematography" },
  { id: "animation_2d", label: "2D Animation", description: "Traditional or digital 2D" },
  { id: "animation_3d", label: "3D Animation", description: "Computer-generated 3D" },
  { id: "mixed_media", label: "Mixed Media", description: "Combination of styles" },
];

const STYLE_PRESETS = [
  { id: "cinematic_noir", label: "Cinematic Noir", colors: ["#1a1a2e", "#16213e", "#0f3460", "#e94560"] },
  { id: "vibrant_anime", label: "Vibrant Anime", colors: ["#ff6b6b", "#4ecdc4", "#ffe66d", "#95e1d3"] },
  { id: "gritty_realism", label: "Gritty Realism", colors: ["#2d3436", "#636e72", "#b2bec3", "#dfe6e9"] },
  { id: "neon_cyberpunk", label: "Neon Cyberpunk", colors: ["#0d0221", "#0f084b", "#26408b", "#ff00ff"] },
  { id: "warm_vintage", label: "Warm Vintage", colors: ["#f4e4ba", "#c9b99a", "#8b7355", "#5c4033"] },
  { id: "cold_scifi", label: "Cold Sci-Fi", colors: ["#0a1628", "#1a365d", "#2c5282", "#63b3ed"] },
];

interface StyleSystemState {
  visual_type: string;
  style_preset: string;
  color_palette: string[];
  custom_notes: string;
}

export function WorldBibleView({ projectId }: WorldBibleViewProps) {
  const [activeTab, setActiveTab] = useState<TabType>("characters");
  const [showCharacterEditor, setShowCharacterEditor] = useState(false);
  const [showPitchInput, setShowPitchInput] = useState(false);
  const [selectedItem, setSelectedItem] = useState<any>(null);

  // Style System state
  const [styleSystem, setStyleSystem] = useState<StyleSystemState>({
    visual_type: "animation_2d",
    style_preset: "neon_cyberpunk",
    color_palette: ["#0d0221", "#0f084b", "#26408b", "#ff00ff"],
    custom_notes: "",
  });

  const queryClient = useQueryClient();
  const setGenerating = useAppStore((state) => state.setGenerating);

  const { data: worldBibleResponse, isLoading } = useQuery({
    queryKey: ["world-bible", projectId],
    queryFn: () => projectApi.getWorldBible(projectId),
  });

  const addCharacterMutation = useMutation({
    mutationFn: (character: any) => worldBibleApi.addCharacter(projectId, character),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["world-bible", projectId] });
    },
  });

  const generateMutation = useMutation({
    mutationFn: (pitch: string) => worldBibleApi.generateFromPitch(projectId, pitch),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["world-bible", projectId] });
      queryClient.invalidateQueries({ queryKey: ["context-stats", projectId] });
    },
  });

  const handleGenerateFromPitch = async (pitch: string) => {
    setGenerating(true, "Generating World Bible...");
    try {
      await generateMutation.mutateAsync(pitch);
    } finally {
      setGenerating(false);
    }
  };

  const handleAddCharacter = (character: any) => {
    addCharacterMutation.mutate(character);
  };

  const worldBible = worldBibleResponse?.data;

  const getItems = () => {
    if (!worldBible) return [];
    switch (activeTab) {
      case "characters":
        return worldBible.characters || [];
      case "locations":
        return worldBible.locations || [];
      case "factions":
        return worldBible.factions || [];
      case "props":
        return worldBible.props || [];
      default:
        return [];
    }
  };

  const items = getItems();

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h1 className="text-2xl font-bold">World Bible</h1>
            <p className="text-muted-foreground">
              Define the elements of your story world
            </p>
          </div>
          <div className="flex gap-2">
            <button
              className="btn btn-secondary"
              onClick={() => {
                if (activeTab === "characters") {
                  setSelectedItem(null);
                  setShowCharacterEditor(true);
                }
              }}
            >
              <Plus size={16} />
              Add {activeTab.slice(0, -1)}
            </button>
            <button
              className="btn btn-primary"
              onClick={() => setShowPitchInput(true)}
            >
              <Sparkles size={16} />
              Generate with AI
            </button>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex gap-1 bg-muted p-1 rounded-lg w-fit">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={clsx(
                "flex items-center gap-2 px-4 py-2 rounded-md text-sm font-medium transition-colors",
                activeTab === tab.id
                  ? "bg-background text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {tab.icon}
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6">
        {activeTab === "style" ? (
          /* Style System Tab */
          <div className="max-w-4xl space-y-8">
            {/* Visual Type */}
            <div className="panel p-6">
              <h3 className="text-lg font-semibold mb-4">Visual Type</h3>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {VISUAL_TYPES.map((type) => (
                  <button
                    key={type.id}
                    onClick={() => setStyleSystem({ ...styleSystem, visual_type: type.id })}
                    className={clsx(
                      "p-4 rounded-lg border-2 transition-all text-left",
                      styleSystem.visual_type === type.id
                        ? "border-accent bg-accent/10"
                        : "border-border hover:border-muted-foreground"
                    )}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-medium">{type.label}</span>
                      {styleSystem.visual_type === type.id && (
                        <Check size={16} className="text-accent" />
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">{type.description}</p>
                  </button>
                ))}
              </div>
            </div>

            {/* Style Preset */}
            <div className="panel p-6">
              <h3 className="text-lg font-semibold mb-4">Style Preset</h3>
              <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                {STYLE_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    onClick={() => setStyleSystem({
                      ...styleSystem,
                      style_preset: preset.id,
                      color_palette: preset.colors
                    })}
                    className={clsx(
                      "p-4 rounded-lg border-2 transition-all text-left",
                      styleSystem.style_preset === preset.id
                        ? "border-accent bg-accent/10"
                        : "border-border hover:border-muted-foreground"
                    )}
                  >
                    <div className="flex items-center justify-between mb-3">
                      <span className="font-medium">{preset.label}</span>
                      {styleSystem.style_preset === preset.id && (
                        <Check size={16} className="text-accent" />
                      )}
                    </div>
                    <div className="flex gap-1">
                      {preset.colors.map((color, i) => (
                        <div
                          key={i}
                          className="w-6 h-6 rounded"
                          style={{ backgroundColor: color }}
                        />
                      ))}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Color Palette */}
            <div className="panel p-6">
              <h3 className="text-lg font-semibold mb-4">Color Palette</h3>
              <div className="flex gap-4 mb-4">
                {styleSystem.color_palette.map((color, i) => (
                  <div key={i} className="flex flex-col items-center gap-2">
                    <div
                      className="w-16 h-16 rounded-lg border border-border"
                      style={{ backgroundColor: color }}
                    />
                    <input
                      type="text"
                      value={color}
                      onChange={(e) => {
                        const newPalette = [...styleSystem.color_palette];
                        newPalette[i] = e.target.value;
                        setStyleSystem({ ...styleSystem, color_palette: newPalette });
                      }}
                      className="w-20 text-xs text-center bg-muted border border-border rounded px-2 py-1 font-mono"
                    />
                  </div>
                ))}
                <button
                  onClick={() => setStyleSystem({
                    ...styleSystem,
                    color_palette: [...styleSystem.color_palette, "#888888"]
                  })}
                  className="w-16 h-16 rounded-lg border-2 border-dashed border-border hover:border-accent flex items-center justify-center text-muted-foreground hover:text-accent transition-colors"
                >
                  <Plus size={24} />
                </button>
              </div>
            </div>

            {/* Custom Notes */}
            <div className="panel p-6">
              <h3 className="text-lg font-semibold mb-4">Style Notes</h3>
              <textarea
                value={styleSystem.custom_notes}
                onChange={(e) => setStyleSystem({ ...styleSystem, custom_notes: e.target.value })}
                placeholder="Add any additional notes about the visual style, cinematography, lighting, etc..."
                className="w-full h-32 bg-muted border border-border rounded-lg p-4 text-sm resize-none focus:outline-none focus:border-accent"
              />
            </div>
          </div>
        ) : isLoading ? (
          <div className="text-muted-foreground">Loading...</div>
        ) : items.length === 0 ? (
          <div className="panel p-12 text-center">
            <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
              {tabs.find((t) => t.id === activeTab)?.icon}
            </div>
            <h3 className="text-lg font-medium mb-2">
              No {activeTab} yet
            </h3>
            <p className="text-muted-foreground mb-6 max-w-md mx-auto">
              Start building your world by adding {activeTab} manually or let AI
              generate them from your story pitch.
            </p>
            <div className="flex gap-3 justify-center">
              <button
                className="btn btn-secondary"
                onClick={() => {
                  if (activeTab === "characters") {
                    setSelectedItem(null);
                    setShowCharacterEditor(true);
                  }
                }}
              >
                <Plus size={16} />
                Add Manually
              </button>
              <button
                className="btn btn-primary"
                onClick={() => setShowPitchInput(true)}
              >
                <Sparkles size={16} />
                Generate with AI
              </button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {items.map((item: any) => (
              <div
                key={item.id || item.name}
                className="panel p-4 hover:border-accent transition-colors cursor-pointer"
                onClick={() => {
                  if (activeTab === "characters") {
                    setSelectedItem(item);
                    setShowCharacterEditor(true);
                  }
                }}
              >
                <div className="flex items-start gap-3">
                  <div
                    className="w-10 h-10 rounded-lg flex items-center justify-center text-white font-bold"
                    style={{ backgroundColor: item.color || "#3b82f6" }}
                  >
                    {item.name?.charAt(0) || "?"}
                  </div>
                  <div className="flex-1 min-w-0">
                    <h3 className="font-semibold truncate">{item.name}</h3>
                    <p className="text-sm text-muted-foreground truncate">
                      {item.role || item.type || item.description}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Modals */}
      <CharacterEditor
        isOpen={showCharacterEditor}
        onClose={() => setShowCharacterEditor(false)}
        onSave={handleAddCharacter}
        initialData={selectedItem}
      />

      <PitchInput
        isOpen={showPitchInput}
        onClose={() => setShowPitchInput(false)}
        onGenerate={handleGenerateFromPitch}
      />
    </div>
  );
}

