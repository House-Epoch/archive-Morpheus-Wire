"use client";

import { FORMAT_CONFIGS } from "@/lib/lucidboard-types";
import { Toolbar } from "./toolbar";
import { Timeline } from "./timeline";
import { DetailPanel } from "./detail-panel";

interface LucidboardProps {
  projectId: string;
  runId: string;
  format: string;
}

export function Lucidboard({ projectId, runId, format }: LucidboardProps) {
  const config = FORMAT_CONFIGS[format] || FORMAT_CONFIGS.storyboard;

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* Toolbar */}
      <Toolbar
        projectId={projectId}
        runId={runId}
        config={config}
      />

      {/* Timeline filmstrip — ~35% height */}
      <div className="h-[35%] min-h-[180px] border-b border-border">
        <Timeline config={config} />
      </div>

      {/* Detail panel — remaining height */}
      <div className="flex-1 min-h-0 overflow-hidden">
        <DetailPanel
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>
    </div>
  );
}
