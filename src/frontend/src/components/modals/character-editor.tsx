"use client";

import { useState, useEffect } from "react";
import { X, User, Eye, Brain, BookOpen, Users } from "lucide-react";
import clsx from "clsx";

interface CharacterEditorProps {
  isOpen: boolean;
  onClose: () => void;
  onSave: (character: any) => void;
  initialData?: any;
}

type TabType = "summary" | "appearance" | "psychology" | "narratives" | "relationships";

const tabs: { id: TabType; label: string; icon: React.ReactNode }[] = [
  { id: "summary", label: "Summary", icon: <User size={16} /> },
  { id: "appearance", label: "Appearance", icon: <Eye size={16} /> },
  { id: "psychology", label: "Psychology", icon: <Brain size={16} /> },
  { id: "narratives", label: "Narratives", icon: <BookOpen size={16} /> },
  { id: "relationships", label: "Relationships", icon: <Users size={16} /> },
];

interface CharacterData {
  name: string;
  type: string;
  role: string;
  description: string;
  color: string;
  // Appearance
  age: string;
  gender: string;
  physical_description: string;
  distinctive_features: string;
  clothing_style: string;
  // Psychology
  personality_traits: string[];
  strengths: string[];
  weaknesses: string[];
  fears: string[];
  desires: string[];
  // Narratives
  goals: string[];
  backstory: string;
  arc_summary: string;
  // Relationships
  relationships: { character: string; type: string; description: string }[];
}

const defaultCharacter: CharacterData = {
  name: "",
  type: "supporting",
  role: "",
  description: "",
  color: "#3b82f6",
  age: "",
  gender: "",
  physical_description: "",
  distinctive_features: "",
  clothing_style: "",
  personality_traits: [],
  strengths: [],
  weaknesses: [],
  fears: [],
  desires: [],
  goals: [],
  backstory: "",
  arc_summary: "",
  relationships: [],
};

export function CharacterEditor({
  isOpen,
  onClose,
  onSave,
  initialData,
}: CharacterEditorProps) {
  const [activeTab, setActiveTab] = useState<TabType>("summary");
  const [character, setCharacter] = useState<CharacterData>(defaultCharacter);

  // Temp string states for comma-separated inputs
  const [traitsStr, setTraitsStr] = useState("");
  const [strengthsStr, setStrengthsStr] = useState("");
  const [weaknessesStr, setWeaknessesStr] = useState("");
  const [fearsStr, setFearsStr] = useState("");
  const [desiresStr, setDesiresStr] = useState("");
  const [goalsStr, setGoalsStr] = useState("");

  useEffect(() => {
    if (initialData) {
      setCharacter({ ...defaultCharacter, ...initialData });
      setTraitsStr(initialData.personality_traits?.join(", ") || "");
      setStrengthsStr(initialData.strengths?.join(", ") || "");
      setWeaknessesStr(initialData.weaknesses?.join(", ") || "");
      setFearsStr(initialData.fears?.join(", ") || "");
      setDesiresStr(initialData.desires?.join(", ") || "");
      setGoalsStr(initialData.goals?.join(", ") || "");
    } else {
      setCharacter(defaultCharacter);
      setTraitsStr("");
      setStrengthsStr("");
      setWeaknessesStr("");
      setFearsStr("");
      setDesiresStr("");
      setGoalsStr("");
    }
    setActiveTab("summary");
  }, [initialData, isOpen]);

  if (!isOpen) return null;

  const parseList = (str: string) => str.split(",").map(s => s.trim()).filter(Boolean);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave({
      ...character,
      personality_traits: parseList(traitsStr),
      strengths: parseList(strengthsStr),
      weaknesses: parseList(weaknessesStr),
      fears: parseList(fearsStr),
      desires: parseList(desiresStr),
      goals: parseList(goalsStr),
    });
    onClose();
  };

  const updateField = (field: keyof CharacterData, value: any) => {
    setCharacter(prev => ({ ...prev, [field]: value }));
  };

  const inputClass = "w-full px-3 py-2 bg-muted border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent text-sm";
  const labelClass = "block text-sm font-medium mb-1 text-muted-foreground";

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="panel w-full max-w-3xl max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-border shrink-0">
          <div className="flex items-center gap-3">
            <div
              className="w-10 h-10 rounded-lg flex items-center justify-center text-white font-bold"
              style={{ backgroundColor: character.color }}
            >
              {character.name?.charAt(0) || "?"}
            </div>
            <div>
              <h2 className="text-lg font-semibold">
                {initialData ? "Edit Character" : "New Character"}
              </h2>
              <p className="text-xs text-muted-foreground">
                {character.name || "Unnamed"} • {character.role || "No role"}
              </p>
            </div>
          </div>
          <button onClick={onClose} className="p-1 text-muted-foreground hover:text-foreground">
            <X size={20} />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b border-border shrink-0">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={clsx(
                "flex items-center gap-2 px-4 py-3 text-sm font-medium transition-colors border-b-2 -mb-px",
                activeTab === tab.id
                  ? "border-accent text-accent"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              )}
            >
              {tab.icon}
              {tab.label}
            </button>
          ))}
        </div>

        {/* Content */}
        <form onSubmit={handleSubmit} className="flex-1 overflow-auto p-4">
          {activeTab === "summary" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}>Name *</label>
                  <input type="text" value={character.name} onChange={(e) => updateField("name", e.target.value)} className={inputClass} required />
                </div>
                <div>
                  <label className={labelClass}>Color</label>
                  <div className="flex gap-2">
                    <input type="color" value={character.color} onChange={(e) => updateField("color", e.target.value)} className="w-10 h-10 rounded cursor-pointer" />
                    <input type="text" value={character.color} onChange={(e) => updateField("color", e.target.value)} className={inputClass} />
                  </div>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}>Type</label>
                  <select value={character.type} onChange={(e) => updateField("type", e.target.value)} className={inputClass}>
                    <option value="major">Major Character</option>
                    <option value="supporting">Supporting Character</option>
                    <option value="minor">Minor Character</option>
                  </select>
                </div>
                <div>
                  <label className={labelClass}>Role</label>
                  <input type="text" value={character.role} onChange={(e) => updateField("role", e.target.value)} placeholder="e.g., Protagonist, Mentor" className={inputClass} />
                </div>
              </div>
              <div>
                <label className={labelClass}>Description</label>
                <textarea value={character.description} onChange={(e) => updateField("description", e.target.value)} rows={4} className={inputClass + " resize-none"} placeholder="Brief character summary..." />
              </div>
            </div>
          )}

          {activeTab === "appearance" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}>Age</label>
                  <input type="text" value={character.age} onChange={(e) => updateField("age", e.target.value)} placeholder="e.g., 32, Late 20s" className={inputClass} />
                </div>
                <div>
                  <label className={labelClass}>Gender</label>
                  <input type="text" value={character.gender} onChange={(e) => updateField("gender", e.target.value)} placeholder="e.g., Female, Non-binary" className={inputClass} />
                </div>
              </div>
              <div>
                <label className={labelClass}>Physical Description</label>
                <textarea value={character.physical_description} onChange={(e) => updateField("physical_description", e.target.value)} rows={3} className={inputClass + " resize-none"} placeholder="Height, build, hair, eyes, skin tone..." />
              </div>
              <div>
                <label className={labelClass}>Distinctive Features</label>
                <textarea value={character.distinctive_features} onChange={(e) => updateField("distinctive_features", e.target.value)} rows={2} className={inputClass + " resize-none"} placeholder="Scars, tattoos, unique marks..." />
              </div>
              <div>
                <label className={labelClass}>Clothing Style</label>
                <textarea value={character.clothing_style} onChange={(e) => updateField("clothing_style", e.target.value)} rows={2} className={inputClass + " resize-none"} placeholder="Typical attire, accessories..." />
              </div>
            </div>
          )}

          {activeTab === "psychology" && (
            <div className="space-y-4">
              <div>
                <label className={labelClass}>Personality Traits (comma-separated)</label>
                <input type="text" value={traitsStr} onChange={(e) => setTraitsStr(e.target.value)} placeholder="brave, stubborn, loyal" className={inputClass} />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}>Strengths (comma-separated)</label>
                  <input type="text" value={strengthsStr} onChange={(e) => setStrengthsStr(e.target.value)} placeholder="leadership, combat skills" className={inputClass} />
                </div>
                <div>
                  <label className={labelClass}>Weaknesses (comma-separated)</label>
                  <input type="text" value={weaknessesStr} onChange={(e) => setWeaknessesStr(e.target.value)} placeholder="impulsive, trust issues" className={inputClass} />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}>Fears (comma-separated)</label>
                  <input type="text" value={fearsStr} onChange={(e) => setFearsStr(e.target.value)} placeholder="abandonment, failure" className={inputClass} />
                </div>
                <div>
                  <label className={labelClass}>Desires (comma-separated)</label>
                  <input type="text" value={desiresStr} onChange={(e) => setDesiresStr(e.target.value)} placeholder="redemption, belonging" className={inputClass} />
                </div>
              </div>
            </div>
          )}

          {activeTab === "narratives" && (
            <div className="space-y-4">
              <div>
                <label className={labelClass}>Goals (comma-separated)</label>
                <input type="text" value={goalsStr} onChange={(e) => setGoalsStr(e.target.value)} placeholder="save the kingdom, find the truth" className={inputClass} />
              </div>
              <div>
                <label className={labelClass}>Backstory</label>
                <textarea value={character.backstory} onChange={(e) => updateField("backstory", e.target.value)} rows={5} className={inputClass + " resize-none"} placeholder="Character's history before the story begins..." />
              </div>
              <div>
                <label className={labelClass}>Arc Summary</label>
                <textarea value={character.arc_summary} onChange={(e) => updateField("arc_summary", e.target.value)} rows={3} className={inputClass + " resize-none"} placeholder="How does this character change throughout the story?" />
              </div>
            </div>
          )}

          {activeTab === "relationships" && (
            <div className="space-y-4">
              <p className="text-sm text-muted-foreground">
                Define this character's relationships with other characters in your story.
              </p>
              {character.relationships.map((rel, i) => (
                <div key={i} className="panel p-3 flex gap-3 items-start">
                  <div className="flex-1 grid grid-cols-3 gap-2">
                    <input type="text" value={rel.character} onChange={(e) => {
                      const newRels = [...character.relationships];
                      newRels[i] = { ...rel, character: e.target.value };
                      updateField("relationships", newRels);
                    }} placeholder="Character name" className={inputClass} />
                    <select value={rel.type} onChange={(e) => {
                      const newRels = [...character.relationships];
                      newRels[i] = { ...rel, type: e.target.value };
                      updateField("relationships", newRels);
                    }} className={inputClass}>
                      <option value="ally">Ally</option>
                      <option value="enemy">Enemy</option>
                      <option value="family">Family</option>
                      <option value="romantic">Romantic</option>
                      <option value="mentor">Mentor</option>
                      <option value="rival">Rival</option>
                      <option value="other">Other</option>
                    </select>
                    <input type="text" value={rel.description} onChange={(e) => {
                      const newRels = [...character.relationships];
                      newRels[i] = { ...rel, description: e.target.value };
                      updateField("relationships", newRels);
                    }} placeholder="Description" className={inputClass} />
                  </div>
                  <button type="button" onClick={() => {
                    const newRels = character.relationships.filter((_, idx) => idx !== i);
                    updateField("relationships", newRels);
                  }} className="text-muted-foreground hover:text-red-500">
                    <X size={16} />
                  </button>
                </div>
              ))}
              <button type="button" onClick={() => {
                updateField("relationships", [...character.relationships, { character: "", type: "ally", description: "" }]);
              }} className="btn btn-secondary w-full">
                + Add Relationship
              </button>
            </div>
          )}
        </form>

        {/* Footer */}
        <div className="flex gap-3 p-4 border-t border-border shrink-0">
          <button type="button" onClick={onClose} className="btn btn-secondary flex-1">
            Cancel
          </button>
          <button type="submit" onClick={handleSubmit} className="btn btn-primary flex-1">
            {initialData ? "Save Changes" : "Add Character"}
          </button>
        </div>
      </div>
    </div>
  );
}

