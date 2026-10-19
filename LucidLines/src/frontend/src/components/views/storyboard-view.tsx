"use client";

import { Image, Sparkles, Grid, List, Play, Download, RefreshCw } from "lucide-react";
import { useState } from "react";
import clsx from "clsx";

interface StoryboardViewProps {
  projectId: string;
}

// Mock data for demo
const mockFrames = [
  {
    id: "1",
    frameNumber: 1,
    sceneId: "1",
    shotType: "wide",
    description: "The sterile corridors of the Memory Bureau gleam under harsh fluorescent lights.",
    action: "Maya presses against the wall, her breath steady despite the danger.",
    mood: "Tense, suspenseful",
    hasImage: true,
    imageUrl: "https://placehold.co/1024x576/1a1a2e/ffffff?text=Frame+1",
  },
  {
    id: "2",
    frameNumber: 2,
    sceneId: "1",
    shotType: "medium_close",
    description: "Maya's face in profile, eyes scanning the corridor ahead.",
    action: "She whispers into her earpiece.",
    dialogue: "I'm in. Third floor, east wing.",
    mood: "Focused, determined",
    hasImage: true,
    imageUrl: "https://placehold.co/1024x576/1a1a2e/ffffff?text=Frame+2",
  },
  {
    id: "3",
    frameNumber: 3,
    sceneId: "1",
    shotType: "over_shoulder",
    description: "Two guards patrol the hallway, seen from Maya's perspective.",
    action: "Guards walk past, unaware of Maya's presence.",
    mood: "Dangerous, watchful",
    hasImage: false,
    imageUrl: null,
  },
];

export function StoryboardView({ projectId }: StoryboardViewProps) {
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
  const [selectedFrame, setSelectedFrame] = useState<string | null>(null);
  const [showEmpty, setShowEmpty] = useState(false);

  const frames = showEmpty ? [] : mockFrames;
  const hasContent = frames.length > 0;

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Storyboard</h1>
            <p className="text-muted-foreground">
              Generate and view visual frames for your story
            </p>
          </div>
          <div className="flex gap-2">
            <div className="flex bg-muted rounded-lg p-1">
              <button
                onClick={() => setViewMode("grid")}
                className={clsx(
                  "p-2 rounded",
                  viewMode === "grid" ? "bg-background shadow-sm" : ""
                )}
              >
                <Grid size={16} />
              </button>
              <button
                onClick={() => setViewMode("list")}
                className={clsx(
                  "p-2 rounded",
                  viewMode === "list" ? "bg-background shadow-sm" : ""
                )}
              >
                <List size={16} />
              </button>
            </div>
            <button className="btn btn-secondary">
              <Play size={16} />
              Preview
            </button>
            <button className="btn btn-primary">
              <Sparkles size={16} />
              Generate All Frames
            </button>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6">
        {!hasContent ? (
          <div className="panel p-12 text-center">
            <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
              <Image size={32} className="text-muted-foreground" />
            </div>
            <h3 className="text-lg font-medium mb-2">No storyboard frames yet</h3>
            <p className="text-muted-foreground mb-6 max-w-md mx-auto">
              Generate visual frames from your visual script. Each frame will be
              created using AI image generation with consistent character appearances.
            </p>
            <div className="flex gap-3 justify-center">
              <button className="btn btn-primary" onClick={() => setShowEmpty(false)}>
                <Sparkles size={16} />
                Generate from Visual Script
              </button>
            </div>
          </div>
        ) : viewMode === "grid" ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {frames.map((frame) => (
              <div
                key={frame.id}
                onClick={() => setSelectedFrame(frame.id)}
                className={clsx(
                  "panel overflow-hidden cursor-pointer transition-all",
                  selectedFrame === frame.id ? "ring-2 ring-accent" : "hover:border-accent"
                )}
              >
                {/* Frame Image */}
                <div className="aspect-video bg-muted relative">
                  {frame.hasImage && frame.imageUrl ? (
                    <img
                      src={frame.imageUrl}
                      alt={`Frame ${frame.frameNumber}`}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="absolute inset-0 flex items-center justify-center">
                      <button className="btn btn-primary text-sm">
                        <Sparkles size={14} />
                        Generate
                      </button>
                    </div>
                  )}
                  <div className="absolute top-2 left-2 bg-black/70 text-white text-xs px-2 py-1 rounded">
                    Frame {frame.frameNumber}
                  </div>
                  <div className="absolute top-2 right-2 bg-black/70 text-white text-xs px-2 py-1 rounded capitalize">
                    {frame.shotType.replace("_", " ")}
                  </div>
                </div>

                {/* Frame Info */}
                <div className="p-3">
                  <p className="text-sm line-clamp-2">{frame.description}</p>
                  {frame.dialogue && (
                    <p className="text-xs text-accent mt-1 italic">"{frame.dialogue}"</p>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-4">
            {frames.map((frame) => (
              <div
                key={frame.id}
                className="panel p-4 flex gap-4 hover:border-accent transition-colors cursor-pointer"
              >
                {/* Thumbnail */}
                <div className="w-48 aspect-video bg-muted rounded-lg overflow-hidden flex-shrink-0">
                  {frame.hasImage && frame.imageUrl ? (
                    <img
                      src={frame.imageUrl}
                      alt={`Frame ${frame.frameNumber}`}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center">
                      <Sparkles size={24} className="text-muted-foreground" />
                    </div>
                  )}
                </div>

                {/* Details */}
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="font-semibold">Frame {frame.frameNumber}</span>
                    <span className="text-xs bg-muted px-2 py-0.5 rounded capitalize">
                      {frame.shotType.replace("_", " ")}
                    </span>
                    <span className="text-xs text-muted-foreground">{frame.mood}</span>
                  </div>
                  <p className="text-sm mb-1">{frame.description}</p>
                  <p className="text-xs text-muted-foreground">{frame.action}</p>
                  {frame.dialogue && (
                    <p className="text-sm text-accent mt-2 italic">"{frame.dialogue}"</p>
                  )}
                </div>

                {/* Actions */}
                <div className="flex flex-col gap-2">
                  {frame.hasImage ? (
                    <>
                      <button className="btn btn-secondary text-xs py-1">
                        <RefreshCw size={12} />
                        Regenerate
                      </button>
                      <button className="btn btn-secondary text-xs py-1">
                        <Download size={12} />
                        Download
                      </button>
                    </>
                  ) : (
                    <button className="btn btn-primary text-xs py-1">
                      <Sparkles size={12} />
                      Generate
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

