"use client";

import { useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { Workspace } from "@/components/workspace";

// Mock project data for demo mode
const DEMO_PROJECT = {
  id: "demo-project-001",
  name: "Neon Shadows",
  description: "A cyberpunk noir thriller set in Neo-Tokyo 2087",
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
  settings: {
    genre: "Cyberpunk Noir",
    format: "Limited Series",
    episodes: 8,
  },
};

export default function DemoPage() {
  const setCurrentProject = useAppStore((state) => state.setCurrentProject);

  useEffect(() => {
    setCurrentProject(DEMO_PROJECT.id);
  }, [setCurrentProject]);

  return <Workspace project={DEMO_PROJECT} />;
}

