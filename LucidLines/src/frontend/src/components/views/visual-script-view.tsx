"use client";

import { Film, Plus, Sparkles } from "lucide-react";

interface VisualScriptViewProps {
  projectId: string;
}

export function VisualScriptView({ projectId }: VisualScriptViewProps) {
  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Visual Script</h1>
            <p className="text-muted-foreground">
              Break down scenes into frame-by-frame descriptions
            </p>
          </div>
          <div className="flex gap-2">
            <button className="btn btn-secondary">
              <Plus size={16} />
              Add Frame
            </button>
            <button className="btn btn-primary">
              <Sparkles size={16} />
              Generate Frames
            </button>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6">
        <div className="panel p-12 text-center">
          <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
            <Film size={32} className="text-muted-foreground" />
          </div>
          <h3 className="text-lg font-medium mb-2">No visual script yet</h3>
          <p className="text-muted-foreground mb-6 max-w-md mx-auto">
            Convert your script into a visual breakdown with shot types, camera
            angles, and frame descriptions for storyboard generation.
          </p>
          <div className="flex gap-3 justify-center">
            <button className="btn btn-secondary">
              <Plus size={16} />
              Create Manually
            </button>
            <button className="btn btn-primary">
              <Sparkles size={16} />
              Generate from Script
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

