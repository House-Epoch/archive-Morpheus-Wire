"use client";

import { useState, useEffect, useRef } from "react";
import { cn, fetchAPI } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import { supabase } from "@/lib/supabase";
import { MessageSquare, Settings, FolderPlus, ChevronDown, X, LogOut, User, Shield, Loader2 } from "lucide-react";
import Link from "next/link";
import { NewProjectModal } from "@/components/modals";
import { checkAdminStatus } from "@/lib/admin";

interface Project {
  id: string;
  name: string;
}

export function Header() {
  const {
    assistantOpen,
    setAssistantOpen,
    settingsOpen,
    setSettingsOpen,
    currentProject,
    setCurrentProject,
    setProjectId,
    user,
    signOut,
    workspaceMode,
  } = useAppStore();

  const [projects, setProjects] = useState<Project[]>([]);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [loadingProjects, setLoadingProjects] = useState(false);

  const dropdownRef = useRef<HTMLDivElement>(null);
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    loadProjects();
    checkAdminStatus().then((s) => setIsAdmin(s.is_admin));
  }, []);

  // Close dropdowns when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setDropdownOpen(false);
      }
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    };

    if (dropdownOpen || userMenuOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [dropdownOpen, userMenuOpen]);

  const loadProjects = async () => {
    setLoadingProjects(true);
    try {
      const data = await fetchAPI<Project[]>('/api/projects');
      setProjects(data || []);
    } catch (e) {
      console.error('Failed to load projects:', e);
      setProjects([]);
    } finally {
      setLoadingProjects(false);
    }
  };

  const handleSelectProject = (project: Project) => {
    setCurrentProject({ id: project.id, name: project.name });
    setProjectId(project.id);
    setDropdownOpen(false);
  };

  const handleSignOut = async () => {
    await supabase.auth.signOut();
    signOut();
    setUserMenuOpen(false);
  };

  return (
    <header className="h-12 bg-card border-b border-border flex items-center justify-between px-4 shrink-0">
      {/* Left: Logo + Project Selector */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 bg-primary rounded flex items-center justify-center">
            <span className="text-primary-foreground font-bold text-xs">G</span>
          </div>
          <span className="font-semibold text-sm">Greenlight</span>
        </div>

        <span className="text-muted-foreground text-xs">/</span>

        {/* Project Dropdown */}
        <div className="relative" ref={dropdownRef}>
          <button
            onClick={() => setDropdownOpen(!dropdownOpen)}
            className="flex items-center gap-2 px-3 py-1.5 rounded hover:bg-secondary text-sm"
          >
            <span className={currentProject ? "text-foreground" : "text-muted-foreground"}>
              {currentProject?.name || "Select Project"}
            </span>
            <ChevronDown className="h-3 w-3 text-muted-foreground" />
          </button>

          {dropdownOpen && (
            <div className="absolute top-full left-0 mt-1 w-64 bg-card border border-border rounded-md shadow-lg z-50">
              <div className="p-2">
                <button
                  onClick={() => {
                    setNewProjectOpen(true);
                    setDropdownOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded hover:bg-secondary text-sm text-primary"
                >
                  <FolderPlus className="h-4 w-4" />
                  New Project
                </button>
                {currentProject && (
                  <button
                    onClick={() => {
                      setCurrentProject(null);
                      setProjectId("");
                      setDropdownOpen(false);
                    }}
                    className="w-full flex items-center gap-2 px-3 py-2 rounded hover:bg-secondary text-sm text-muted-foreground"
                  >
                    <X className="h-4 w-4" />
                    View All Projects
                  </button>
                )}
              </div>
              {loadingProjects ? (
                <div className="flex items-center justify-center p-4">
                  <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                </div>
              ) : projects.length > 0 ? (
                <>
                  <div className="border-t border-border" />
                  <div className="p-2 max-h-60 overflow-y-auto">
                    {projects.map((project) => (
                      <button
                        key={project.id}
                        onClick={() => handleSelectProject(project)}
                        className={cn(
                          "w-full text-left px-3 py-2 rounded text-sm hover:bg-secondary",
                          currentProject?.id === project.id && "bg-secondary"
                        )}
                      >
                        {project.name}
                      </button>
                    ))}
                  </div>
                </>
              ) : (
                <div className="p-3 border-t border-border">
                  <p className="text-xs text-muted-foreground text-center mb-2">
                    No projects yet — create one to get started
                  </p>
                  <button
                    onClick={() => {
                      setNewProjectOpen(true);
                      setDropdownOpen(false);
                    }}
                    className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded bg-primary/10 hover:bg-primary/20 text-sm text-primary transition-colors"
                  >
                    <FolderPlus className="h-4 w-4" />
                    New Project
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Current tab breadcrumb */}
        {currentProject && (
          <>
            <span className="text-muted-foreground text-xs">/</span>
            <span className="text-xs text-muted-foreground capitalize">{workspaceMode}</span>
          </>
        )}
      </div>

      {/* Right: Actions */}
      <div className="flex items-center gap-2">
        {/* Settings */}
        <button
          onClick={() => setSettingsOpen(true)}
          className="p-2 hover:bg-secondary rounded"
        >
          <Settings className="h-4 w-4 text-muted-foreground" />
        </button>

        {/* Assistant Toggle */}
        <button
          onClick={() => setAssistantOpen(!assistantOpen)}
          className={cn(
            "p-2 rounded transition-colors",
            assistantOpen
              ? "bg-primary text-primary-foreground"
              : "hover:bg-secondary text-muted-foreground"
          )}
        >
          <MessageSquare className="h-4 w-4" />
        </button>

        {/* User Menu */}
        <div className="relative" ref={userMenuRef}>
          <button
            onClick={() => setUserMenuOpen(!userMenuOpen)}
            className="flex items-center gap-1.5 px-2 py-1.5 rounded hover:bg-secondary text-sm"
          >
            <User className="h-4 w-4 text-muted-foreground" />
            <span className="text-xs text-muted-foreground max-w-[120px] truncate">
              {user?.email || "Account"}
            </span>
          </button>

          {userMenuOpen && (
            <div className="absolute top-full right-0 mt-1 w-48 bg-card border border-border rounded-md shadow-lg z-50">
              <div className="p-2">
                <div className="px-3 py-2 text-xs text-muted-foreground truncate">
                  {user?.email}
                </div>
                {isAdmin && (
                  <>
                    <div className="border-t border-border my-1" />
                    <Link
                      href="/admin"
                      onClick={() => setUserMenuOpen(false)}
                      className="w-full flex items-center gap-2 px-3 py-2 rounded hover:bg-secondary text-sm text-[#a3a3a3]"
                    >
                      <Shield className="h-4 w-4" />
                      Admin Dashboard
                    </Link>
                  </>
                )}
                <div className="border-t border-border my-1" />
                <button
                  onClick={handleSignOut}
                  className="w-full flex items-center gap-2 px-3 py-2 rounded hover:bg-secondary text-sm text-red-400"
                >
                  <LogOut className="h-4 w-4" />
                  Sign Out
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Modals */}
      <NewProjectModal
        open={newProjectOpen}
        onOpenChange={setNewProjectOpen}
        onProjectCreated={() => {
          loadProjects();
        }}
      />
    </header>
  );
}
