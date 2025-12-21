"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projectApi, worldBibleApi } from "@/lib/api";
import { Users, MapPin, Shield, Package, Plus, Sparkles } from "lucide-react";
import clsx from "clsx";
import { CharacterEditor } from "@/components/modals/character-editor";
import { PitchInput } from "@/components/modals/pitch-input";
import { useAppStore } from "@/lib/store";

interface WorldBibleViewProps {
  projectId: string;
}

type TabType = "characters" | "locations" | "factions" | "props";

const tabs: { id: TabType; label: string; icon: React.ReactNode }[] = [
  { id: "characters", label: "Characters", icon: <Users size={18} /> },
  { id: "locations", label: "Locations", icon: <MapPin size={18} /> },
  { id: "factions", label: "Factions", icon: <Shield size={18} /> },
  { id: "props", label: "Props", icon: <Package size={18} /> },
];

export function WorldBibleView({ projectId }: WorldBibleViewProps) {
  const [activeTab, setActiveTab] = useState<TabType>("characters");
  const [showCharacterEditor, setShowCharacterEditor] = useState(false);
  const [showPitchInput, setShowPitchInput] = useState(false);
  const [selectedItem, setSelectedItem] = useState<any>(null);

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
        {isLoading ? (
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

