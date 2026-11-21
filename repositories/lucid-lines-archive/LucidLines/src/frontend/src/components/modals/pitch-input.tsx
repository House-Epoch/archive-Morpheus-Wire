"use client";

import { useState } from "react";
import { X, Sparkles, Loader2 } from "lucide-react";

interface PitchInputProps {
  isOpen: boolean;
  onClose: () => void;
  onGenerate: (pitch: string) => Promise<void>;
}

export function PitchInput({ isOpen, onClose, onGenerate }: PitchInputProps) {
  const [pitch, setPitch] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pitch.trim()) return;

    setIsGenerating(true);
    try {
      await onGenerate(pitch);
      onClose();
    } catch (error) {
      console.error("Generation failed:", error);
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="panel w-full max-w-2xl max-h-[90vh] overflow-auto">
        <div className="flex items-center justify-between p-4 border-b border-border">
          <div className="flex items-center gap-2">
            <Sparkles size={20} className="text-accent" />
            <h2 className="text-lg font-semibold">Generate World Bible from Pitch</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 text-muted-foreground hover:text-foreground"
            disabled={isGenerating}
          >
            <X size={20} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-4 space-y-4">
          <div>
            <label className="block text-sm font-medium mb-2">
              Describe your story
            </label>
            <p className="text-sm text-muted-foreground mb-3">
              Enter your story pitch, concept, or synopsis. AI will extract
              characters, locations, factions, and important props to build your
              World Bible.
            </p>
            <textarea
              value={pitch}
              onChange={(e) => setPitch(e.target.value)}
              rows={10}
              placeholder="In a dystopian future where memories can be bought and sold, a young memory thief named Maya discovers she possesses a rare ability to create false memories indistinguishable from real ones. When she accidentally implants a memory that reveals a government conspiracy, she becomes the target of both the authoritarian Memory Bureau and a rebel faction seeking to use her gift to rewrite history..."
              className="w-full px-3 py-2 bg-muted border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-accent resize-none"
              disabled={isGenerating}
            />
          </div>

          <div className="bg-accent/10 rounded-lg p-4">
            <h4 className="font-medium text-sm mb-2">Tips for a good pitch:</h4>
            <ul className="text-sm text-muted-foreground space-y-1">
              <li>• Include main character names and their roles</li>
              <li>• Describe key locations where the story takes place</li>
              <li>• Mention any factions, organizations, or groups</li>
              <li>• Note important objects or MacGuffins</li>
              <li>• Outline the central conflict or goal</li>
            </ul>
          </div>

          <div className="flex gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="btn btn-secondary flex-1"
              disabled={isGenerating}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn-primary flex-1"
              disabled={isGenerating || !pitch.trim()}
            >
              {isGenerating ? (
                <>
                  <Loader2 size={16} className="animate-spin" />
                  Generating...
                </>
              ) : (
                <>
                  <Sparkles size={16} />
                  Generate World Bible
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

