"use client";

import { Image as ImageIcon } from "lucide-react";

export function StoryboardView() {
  return (
    <div className="flex-1 flex items-center justify-center">
      <div className="text-center space-y-4">
        <ImageIcon className="h-12 w-12 text-muted-foreground mx-auto" />
        <div>
          <h3 className="font-medium text-lg">Storyboard</h3>
          <p className="text-sm text-muted-foreground mt-1">
            Storyboard viewing and production will be handled by Lucidboard
          </p>
        </div>
        <div className="px-3 py-1.5 bg-secondary rounded-full text-xs text-muted-foreground inline-block">
          Coming in Sprint 3
        </div>
      </div>
    </div>
  );
}
