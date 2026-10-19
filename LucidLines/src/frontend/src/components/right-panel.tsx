"use client";

import { useAppStore, RightPanelView } from "@/lib/store";
import { useQuery } from "@tanstack/react-query";
import { contextApi } from "@/lib/api";
import { Network, MessageSquare, Settings2, History } from "lucide-react";
import clsx from "clsx";

interface RightPanelProps {
  isOpen: boolean;
  projectId: string;
}

interface TabItem {
  id: RightPanelView;
  label: string;
  icon: React.ReactNode;
}

const tabs: TabItem[] = [
  { id: "context", label: "Context", icon: <Network size={16} /> },
  { id: "chat", label: "Chat", icon: <MessageSquare size={16} /> },
  { id: "properties", label: "Properties", icon: <Settings2 size={16} /> },
  { id: "history", label: "History", icon: <History size={16} /> },
];

export function RightPanel({ isOpen, projectId }: RightPanelProps) {
  const rightPanelView = useAppStore((state) => state.rightPanelView);
  const setRightPanelView = useAppStore((state) => state.setRightPanelView);
  const selectedElement = useAppStore((state) => state.selectedElement);

  const { data: statsResponse } = useQuery({
    queryKey: ["context-stats", projectId],
    queryFn: () => contextApi.getStats(projectId),
    enabled: isOpen && rightPanelView === "context",
  });

  if (!isOpen) return null;

  const stats = statsResponse?.data;

  return (
    <aside className="w-80 border-l border-border bg-panel-bg flex flex-col">
      {/* Tabs */}
      <div className="flex border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setRightPanelView(tab.id)}
            className={clsx(
              "flex-1 flex items-center justify-center gap-2 py-3 text-sm transition-colors",
              rightPanelView === tab.id
                ? "text-accent border-b-2 border-accent bg-accent/5"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            {tab.icon}
            <span className="hidden lg:inline">{tab.label}</span>
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-4">
        {rightPanelView === "context" && (
          <div className="space-y-4">
            <h3 className="font-semibold">Context Overview</h3>
            {stats ? (
              <div className="grid grid-cols-2 gap-3">
                <div className="panel p-3">
                  <div className="text-2xl font-bold text-accent">
                    {stats.nodeCount}
                  </div>
                  <div className="text-xs text-muted-foreground">Total Nodes</div>
                </div>
                <div className="panel p-3">
                  <div className="text-2xl font-bold text-accent">
                    {stats.edgeCount}
                  </div>
                  <div className="text-xs text-muted-foreground">Connections</div>
                </div>
                <div className="panel p-3">
                  <div className="text-2xl font-bold">{stats.characterCount}</div>
                  <div className="text-xs text-muted-foreground">Characters</div>
                </div>
                <div className="panel p-3">
                  <div className="text-2xl font-bold">{stats.locationCount}</div>
                  <div className="text-xs text-muted-foreground">Locations</div>
                </div>
              </div>
            ) : (
              <p className="text-muted-foreground text-sm">
                No context data yet. Start by creating your World Bible.
              </p>
            )}
          </div>
        )}

        {rightPanelView === "chat" && (
          <div className="space-y-4">
            <h3 className="font-semibold">AI Assistant</h3>
            <p className="text-muted-foreground text-sm">
              Chat with AI about your story. Coming soon...
            </p>
          </div>
        )}

        {rightPanelView === "properties" && (
          <div className="space-y-4">
            <h3 className="font-semibold">Properties</h3>
            {selectedElement ? (
              <p className="text-sm">Selected: {selectedElement.type} - {selectedElement.id}</p>
            ) : (
              <p className="text-muted-foreground text-sm">
                Select an element to view its properties.
              </p>
            )}
          </div>
        )}

        {rightPanelView === "history" && (
          <div className="space-y-4">
            <h3 className="font-semibold">History</h3>
            <p className="text-muted-foreground text-sm">
              Recent changes will appear here.
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}

