"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Textarea, Label } from "@/components/ui/Input";
import { storiesAPI, pitchesAPI } from "@/lib/api";

const LENGTH_TIERS = [
  { value: "short_form", label: "Short Form", desc: "< 3 min, 500-1,500 words", features: [] },
  { value: "short_story", label: "Short Story", desc: "3-10 min, 1,500-5,000 words", features: [] },
  { value: "medium_production", label: "Medium Production", desc: "12-15 min, 5,000-8,000 words", features: ["Character arcs", "1 subplot", "Relationship tracking"] },
  { value: "full_production", label: "Full Production", desc: "30-45 min, 15,000-25,000 words", features: ["Full arcs", "2 subplots", "Chronograph enabled"] },
  { value: "feature_length", label: "Feature Length", desc: "90-210 min, 60,000-120,000 words", features: ["Everything", "500-point emotional library"] },
];

const GENRES = [
  "Fantasy", "Sci-Fi", "Romance", "Thriller", "Horror",
  "Mystery", "Drama", "Comedy", "Action", "Historical",
];

const ARC_TYPES = [
  { value: "transformation", label: "Transformation", desc: "Character starts flawed, transforms through struggle" },
  { value: "fall", label: "Fall", desc: "Character descends from grace to ruin" },
  { value: "test", label: "Test", desc: "Character is tested and proves their worth" },
  { value: "growth", label: "Growth", desc: "Character learns and matures" },
];

const ROLES = ["Protagonist", "Antagonist", "Ally", "Other"];

const ENTITY_SYMBOLS = ["◆", "■", "▲", "●", "⬡", "⬢"];
const ENTITY_COLORS = ["#4A90D9", "#E53935", "#7CB342", "#FFB300", "#8E24AA", "#00897B"];

type Character = {
  id: string;
  name: string;
  tag: string;
  role: string;
  arc: string;
  description: string;
  symbol: string;
  color: string;
};

type WizardStep = "basics" | "length" | "cast" | "review";

export default function NewStoryPage() {
  const router = useRouter();
  const [currentStep, setCurrentStep] = useState<WizardStep>("basics");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formData, setFormData] = useState({
    title: "",
    prompt: "",
    genre: "",
    length_tier: "medium_production",
  });
  const [characters, setCharacters] = useState<Character[]>([]);
  const [showAddCharacter, setShowAddCharacter] = useState(false);
  const [newCharacter, setNewCharacter] = useState<Partial<Character>>({
    name: "",
    role: "Protagonist",
    arc: "transformation",
    description: "",
  });

  const steps: WizardStep[] = ["basics", "length", "cast", "review"];
  const stepLabels = { basics: "Basics", length: "Length", cast: "Cast", review: "Review" };
  const currentStepIndex = steps.indexOf(currentStep);
  
  const handleSubmit = async () => {
    setIsSubmitting(true);
    try {
      const storyData = {
        ...formData,
        active_entities: characters.map(c => c.tag),
      };
      const story = await storiesAPI.create(storyData);
      router.push(`/stories/${(story as { id: string }).id}`);
    } catch (error) {
      console.error("Failed to create story:", error);
      setIsSubmitting(false);
    }
  };

  const handleSaveAsPitch = async () => {
    try {
      await pitchesAPI.create({
        title: formData.title,
        prompt: formData.prompt,
        genre: formData.genre,
        length_tier: formData.length_tier,
      });
      alert("Saved as pitch!");
    } catch (error) {
      console.error("Failed to save pitch:", error);
    }
  };

  const addCharacter = () => {
    if (!newCharacter.name) return;
    const index = characters.length;
    const char: Character = {
      id: crypto.randomUUID(),
      name: newCharacter.name || "",
      tag: `[CHAR_${newCharacter.name?.toUpperCase().replace(/\s+/g, "_")}]`,
      role: newCharacter.role || "Other",
      arc: newCharacter.arc || "transformation",
      description: newCharacter.description || "",
      symbol: ENTITY_SYMBOLS[index % ENTITY_SYMBOLS.length],
      color: ENTITY_COLORS[index % ENTITY_COLORS.length],
    };
    setCharacters([...characters, char]);
    setNewCharacter({ name: "", role: "Protagonist", arc: "transformation", description: "" });
    setShowAddCharacter(false);
  };

  const removeCharacter = (id: string) => {
    setCharacters(characters.filter(c => c.id !== id));
  };

  const nextStep = () => {
    const next = steps[currentStepIndex + 1];
    if (next) setCurrentStep(next);
  };

  const prevStep = () => {
    const prev = steps[currentStepIndex - 1];
    if (prev) setCurrentStep(prev);
  };

  const canProceed = () => {
    if (currentStep === "basics") return formData.title.length > 0;
    return true;
  };

  return (
    <div className="min-h-screen p-8">
      <div className="max-w-3xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <h1 className="text-2xl font-bold">New Story</h1>
          <Link href="/dashboard">
            <Button variant="ghost" size="sm">Close</Button>
          </Link>
        </div>

        {/* Progress Indicator */}
        <div className="flex items-center gap-2 mb-8 p-4 bg-[var(--card)] rounded-lg">
          {steps.map((step, i) => (
            <div key={step} className="flex items-center">
              <button
                onClick={() => i <= currentStepIndex && setCurrentStep(step)}
                className={`flex items-center gap-2 px-3 py-1 rounded-full text-sm transition-colors ${
                  i === currentStepIndex
                    ? "bg-[var(--primary)] text-white"
                    : i < currentStepIndex
                    ? "bg-[var(--secondary)] text-white"
                    : "bg-[var(--border)] text-[var(--muted)]"
                }`}
              >
                {i < currentStepIndex ? "✓" : i + 1} {stepLabels[step]}
              </button>
              {i < steps.length - 1 && (
                <div className={`w-8 h-0.5 mx-1 ${i < currentStepIndex ? "bg-[var(--secondary)]" : "bg-[var(--border)]"}`} />
              )}
            </div>
          ))}
        </div>

        {/* Step Content */}
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>
              {currentStep === "basics" && "Step 1: Basics"}
              {currentStep === "length" && "Step 2: Length Tier"}
              {currentStep === "cast" && "Step 3: Cast"}
              {currentStep === "review" && "Step 4: Review"}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            {/* BASICS STEP */}
            {currentStep === "basics" && (
              <>
                <div className="space-y-2">
                  <Label htmlFor="title">Title</Label>
                  <Input
                    id="title"
                    value={formData.title}
                    onChange={(e) => setFormData({ ...formData, title: e.target.value })}
                    placeholder="The Jade Conspiracy"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="prompt">Pitch / Premise</Label>
                  <Textarea
                    id="prompt"
                    value={formData.prompt}
                    onChange={(e) => setFormData({ ...formData, prompt: e.target.value })}
                    placeholder="A courtesan in the imperial palace discovers a conspiracy that threatens the throne..."
                    rows={4}
                  />
                </div>
                <div className="space-y-2">
                  <Label>Genre</Label>
                  <div className="flex flex-wrap gap-2">
                    {GENRES.map((genre) => (
                      <button
                        key={genre}
                        type="button"
                        className={`px-3 py-1.5 rounded-lg text-sm border transition-colors ${
                          formData.genre === genre
                            ? "border-[var(--primary)] bg-[var(--primary)]/20 text-[var(--primary)]"
                            : "border-[var(--border)] hover:border-[var(--primary)]"
                        }`}
                        onClick={() => setFormData({ ...formData, genre })}
                      >
                        {genre}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {/* LENGTH STEP */}
            {currentStep === "length" && (
              <>
                <p className="text-[var(--muted)]">How long should your story be?</p>
                <div className="space-y-2">
                  {LENGTH_TIERS.map((tier) => (
                    <div
                      key={tier.value}
                      className={`p-4 rounded-lg border cursor-pointer transition-colors ${
                        formData.length_tier === tier.value
                          ? "border-[var(--primary)] bg-[var(--primary)]/10"
                          : "border-[var(--border)] hover:border-[var(--primary)]/50"
                      }`}
                      onClick={() => setFormData({ ...formData, length_tier: tier.value })}
                    >
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="font-medium">{tier.label}</div>
                          <div className="text-sm text-[var(--muted)]">{tier.desc}</div>
                          {tier.features.length > 0 && (
                            <div className="flex gap-2 mt-2">
                              {tier.features.map((f) => (
                                <span key={f} className="text-xs text-[var(--secondary)]">✓ {f}</span>
                              ))}
                            </div>
                          )}
                        </div>
                        <span className={formData.length_tier === tier.value ? "text-[var(--primary)]" : "text-[var(--muted)]"}>
                          {formData.length_tier === tier.value ? "●" : "○"}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}

            {/* CAST STEP */}
            {currentStep === "cast" && (
              <>
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <Label>Characters</Label>
                    <Button size="sm" variant="secondary" onClick={() => setShowAddCharacter(true)}>
                      + Add Character
                    </Button>
                  </div>
                  {characters.length === 0 ? (
                    <p className="text-sm text-[var(--muted)] py-4 text-center">
                      No characters added yet. You can add them now or later.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {characters.map((char) => (
                        <div key={char.id} className="flex items-center gap-3 p-3 bg-[var(--card)] rounded-lg border border-[var(--border)]">
                          <span className="glyph text-xl" style={{ color: char.color }}>{char.symbol}</span>
                          <div className="flex-1">
                            <div className="font-medium">{char.name}</div>
                            <div className="text-xs text-[var(--muted)]">{char.tag} • {char.role} • {char.arc}</div>
                          </div>
                          <Button size="sm" variant="ghost" onClick={() => removeCharacter(char.id)}>✕</Button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Add Character Modal */}
                {showAddCharacter && (
                  <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
                    <div className="bg-[var(--card)] rounded-lg p-6 max-w-md w-full mx-4">
                      <h3 className="text-lg font-bold mb-4">Add Character</h3>
                      <div className="space-y-4">
                        <div>
                          <Label>Name</Label>
                          <Input
                            value={newCharacter.name || ""}
                            onChange={(e) => setNewCharacter({ ...newCharacter, name: e.target.value })}
                            placeholder="Mei"
                          />
                        </div>
                        <div>
                          <Label>Role</Label>
                          <div className="flex gap-2">
                            {ROLES.map((role) => (
                              <button
                                key={role}
                                type="button"
                                className={`px-3 py-1 rounded text-sm border ${
                                  newCharacter.role === role
                                    ? "border-[var(--primary)] bg-[var(--primary)]/20"
                                    : "border-[var(--border)]"
                                }`}
                                onClick={() => setNewCharacter({ ...newCharacter, role })}
                              >
                                {role}
                              </button>
                            ))}
                          </div>
                        </div>
                        <div>
                          <Label>Arc Type</Label>
                          <select
                            className="w-full p-2 rounded border border-[var(--border)] bg-[var(--background)]"
                            value={newCharacter.arc}
                            onChange={(e) => setNewCharacter({ ...newCharacter, arc: e.target.value })}
                          >
                            {ARC_TYPES.map((arc) => (
                              <option key={arc.value} value={arc.value}>{arc.label}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <Label>Brief Description</Label>
                          <Textarea
                            value={newCharacter.description || ""}
                            onChange={(e) => setNewCharacter({ ...newCharacter, description: e.target.value })}
                            placeholder="A courtesan who weaponizes beauty..."
                            rows={2}
                          />
                        </div>
                      </div>
                      <div className="flex gap-2 mt-6">
                        <Button onClick={addCharacter} disabled={!newCharacter.name}>Add</Button>
                        <Button variant="secondary" onClick={() => setShowAddCharacter(false)}>Cancel</Button>
                      </div>
                    </div>
                  </div>
                )}
              </>
            )}

            {/* REVIEW STEP */}
            {currentStep === "review" && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-4 text-sm">
                  <div><span className="text-[var(--muted)]">Title:</span> {formData.title}</div>
                  <div><span className="text-[var(--muted)]">Genre:</span> {formData.genre || "Not set"}</div>
                  <div><span className="text-[var(--muted)]">Length:</span> {LENGTH_TIERS.find(t => t.value === formData.length_tier)?.label}</div>
                  <div><span className="text-[var(--muted)]">Characters:</span> {characters.length}</div>
                </div>
                {formData.prompt && (
                  <div>
                    <div className="text-sm text-[var(--muted)] mb-1">Premise:</div>
                    <p className="text-sm">{formData.prompt}</p>
                  </div>
                )}
                {characters.length > 0 && (
                  <div>
                    <div className="text-sm text-[var(--muted)] mb-2">Cast:</div>
                    <div className="flex gap-4">
                      {characters.map((char) => (
                        <div key={char.id} className="text-center">
                          <span className="glyph text-2xl" style={{ color: char.color }}>{char.symbol}</span>
                          <div className="text-xs">{char.name}</div>
                          <div className="text-xs text-[var(--muted)]">{char.arc}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Navigation */}
        <div className="flex items-center justify-between">
          <Button variant="ghost" onClick={handleSaveAsPitch} disabled={!formData.title}>
            Save as Pitch
          </Button>
          <div className="flex gap-2">
            {currentStepIndex > 0 && (
              <Button variant="secondary" onClick={prevStep}>Back</Button>
            )}
            {currentStepIndex < steps.length - 1 ? (
              <Button onClick={nextStep} disabled={!canProceed()}>Continue</Button>
            ) : (
              <Button onClick={handleSubmit} disabled={isSubmitting || !formData.title}>
                {isSubmitting ? "Creating..." : "Create Story →"}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

