"use client";

import { useQuery } from "@tanstack/react-query";
import { contextApi } from "@/lib/api";
import { Network, ZoomIn, ZoomOut, Maximize2 } from "lucide-react";

interface ContextGraphViewProps {
  projectId: string;
}

export function ContextGraphView({ projectId }: ContextGraphViewProps) {
  const { data: graphResponse, isLoading } = useQuery({
    queryKey: ["context-graph", projectId],
    queryFn: () => contextApi.getGraph(projectId),
  });

  const graph = graphResponse?.data;
  const hasData = graph && (graph.nodes?.length > 0 || graph.edges?.length > 0);

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Context Graph</h1>
            <p className="text-muted-foreground">
              Visualize connections between story elements
            </p>
          </div>
          {hasData && (
            <div className="flex gap-2">
              <button className="btn btn-secondary p-2">
                <ZoomOut size={16} />
              </button>
              <button className="btn btn-secondary p-2">
                <ZoomIn size={16} />
              </button>
              <button className="btn btn-secondary p-2">
                <Maximize2 size={16} />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden relative">
        {isLoading ? (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-muted-foreground">Loading graph...</div>
          </div>
        ) : !hasData ? (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="panel p-12 text-center max-w-md">
              <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
                <Network size={32} className="text-muted-foreground" />
              </div>
              <h3 className="text-lg font-medium mb-2">No graph data yet</h3>
              <p className="text-muted-foreground">
                The context graph will populate as you add elements to your World
                Bible and create connections between characters, locations, and
                plot points.
              </p>
            </div>
          </div>
        ) : (
          <div className="absolute inset-0 bg-muted/20">
            {/* Graph visualization placeholder */}
            <div className="absolute inset-0 flex items-center justify-center">
              <div className="text-center">
                <Network size={64} className="mx-auto text-accent mb-4" />
                <p className="text-muted-foreground">
                  Graph visualization with {graph.nodes?.length || 0} nodes and{" "}
                  {graph.edges?.length || 0} edges
                </p>
                <p className="text-sm text-muted-foreground mt-2">
                  (Interactive graph visualization coming soon)
                </p>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Stats bar */}
      {hasData && (
        <div className="p-4 border-t border-border bg-panel-bg flex items-center gap-6 text-sm">
          <div>
            <span className="text-muted-foreground">Nodes:</span>{" "}
            <span className="font-medium">{graph.nodes?.length || 0}</span>
          </div>
          <div>
            <span className="text-muted-foreground">Edges:</span>{" "}
            <span className="font-medium">{graph.edges?.length || 0}</span>
          </div>
        </div>
      )}
    </div>
  );
}

