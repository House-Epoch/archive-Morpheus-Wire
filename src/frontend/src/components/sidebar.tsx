"use client";

import { useAppStore, WorkspaceView } from "@/lib/store";
import {
  LayoutDashboard,
  BookOpen,
  GitBranch,
  FileText,
  Film,
  Image,
  Network,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import clsx from "clsx";

interface SidebarProps {
  isOpen: boolean;
  projectId: string;
}

interface NavItem {
  id: WorkspaceView;
  label: string;
  icon: React.ReactNode;
  description: string;
}

const navItems: NavItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    icon: <LayoutDashboard size={20} />,
    description: "Project overview",
  },
  {
    id: "world-bible",
    label: "World Bible",
    icon: <BookOpen size={20} />,
    description: "Characters, locations, factions",
  },
  {
    id: "narrative",
    label: "Narrative",
    icon: <GitBranch size={20} />,
    description: "Plot structure and arcs",
  },
  {
    id: "script",
    label: "Script",
    icon: <FileText size={20} />,
    description: "Write your screenplay",
  },
  {
    id: "visual-script",
    label: "Visual Script",
    icon: <Film size={20} />,
    description: "Frame-by-frame breakdown",
  },
  {
    id: "storyboard",
    label: "Storyboard",
    icon: <Image size={20} />,
    description: "Generate visual frames",
  },
  {
    id: "context-graph",
    label: "Context Graph",
    icon: <Network size={20} />,
    description: "Visualize story connections",
  },
];

export function Sidebar({ isOpen, projectId }: SidebarProps) {
  const workspaceView = useAppStore((state) => state.workspaceView);
  const setWorkspaceView = useAppStore((state) => state.setWorkspaceView);
  const toggleLeftSidebar = useAppStore((state) => state.toggleLeftSidebar);

  return (
    <aside
      className={clsx(
        "h-full border-r border-border bg-panel-bg transition-all duration-200 flex flex-col",
        isOpen ? "w-[var(--sidebar-width)]" : "w-[var(--sidebar-collapsed)]"
      )}
    >
      {/* Navigation */}
      <nav className="flex-1 py-4">
        {navItems.map((item) => (
          <button
            key={item.id}
            onClick={() => setWorkspaceView(item.id)}
            className={clsx(
              "w-full flex items-center gap-3 px-4 py-3 transition-colors",
              workspaceView === item.id
                ? "bg-accent/20 text-accent border-r-2 border-accent"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
            title={!isOpen ? item.label : undefined}
          >
            {item.icon}
            {isOpen && (
              <div className="text-left">
                <div className="text-sm font-medium">{item.label}</div>
                <div className="text-xs text-muted-foreground">
                  {item.description}
                </div>
              </div>
            )}
          </button>
        ))}
      </nav>

      {/* Toggle button */}
      <button
        onClick={toggleLeftSidebar}
        className="p-4 border-t border-border text-muted-foreground hover:text-foreground transition-colors"
      >
        {isOpen ? <ChevronLeft size={20} /> : <ChevronRight size={20} />}
      </button>
    </aside>
  );
}

