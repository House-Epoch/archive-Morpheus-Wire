"use client";

import { useState, useEffect, useRef } from "react";
import { cn } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import { supabase } from "@/lib/supabase";
import { MessageSquare, Settings, Home, LogOut, User, Shield } from "lucide-react";
import Link from "next/link";
import { checkAdminStatus } from "@/lib/admin";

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

  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);

  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    checkAdminStatus().then((s) => setIsAdmin(s.is_admin));
  }, []);

  // Close user menu when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    };

    if (userMenuOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [userMenuOpen]);

  const handleGoHome = () => {
    setCurrentProject(null);
    setProjectId("");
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

        {/* Home button — returns to project selection page */}
        {currentProject ? (
          <>
            <span className="text-muted-foreground text-xs">/</span>
            <button
              onClick={handleGoHome}
              className="p-1.5 hover:bg-secondary rounded transition-colors"
              title="Back to Projects"
            >
              <Home className="h-4 w-4 text-muted-foreground" />
            </button>
            <span className="text-muted-foreground text-xs">/</span>
            <span className="text-sm font-medium text-foreground truncate max-w-[200px]">
              {currentProject.name}
            </span>
            <span className="text-muted-foreground text-xs">/</span>
            <span className="text-xs text-muted-foreground capitalize">{workspaceMode}</span>
          </>
        ) : (
          <>
            <span className="text-muted-foreground text-xs">/</span>
            <span className="text-sm text-muted-foreground">Projects</span>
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

    </header>
  );
}
