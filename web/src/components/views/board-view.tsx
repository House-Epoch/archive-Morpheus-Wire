"use client";

import { useAppStore } from "@/lib/store";
import { Lucidboard } from "../lucidboard/lucidboard";
import { LayoutPanelTop } from "lucide-react";

/**
 * BoardView — Top-level timeline editor view.
 * Reads production state from store and renders Lucidboard
 * when a produce run is available, otherwise shows empty state.
 */
export function BoardView() {
  const projectId = useAppStore((s) => s.projectId);
  const runId = useAppStore((s) => s.productionRunId);
  const format = useAppStore((s) => s.productionFormat);
  const setWorkspaceMode = useAppStore((s) => s.setWorkspaceMode);

  if (!runId || !format) {
    return (
      <div className="flex-1 flex items-center justify-center h-full">
        <div className="text-center space-y-4">
          <LayoutPanelTop className="h-12 w-12 text-muted-foreground mx-auto" />
          <div>
            <h3 className="font-medium text-lg">Board</h3>
            <p className="text-sm text-muted-foreground mt-1">
              Run a production first to populate the timeline board.
            </p>
          </div>
          <button
            onClick={() => setWorkspaceMode("produce")}
            className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm hover:bg-primary/90"
          >
            Go to Produce
          </button>
        </div>
      </div>
    );
  }

  return <Lucidboard projectId={projectId} runId={runId} format={format} />;
}
