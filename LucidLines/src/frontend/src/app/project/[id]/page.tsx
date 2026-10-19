"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { projectApi } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { Workspace } from "@/components/workspace";

export default function ProjectPage() {
  const params = useParams();
  const projectId = params.id as string;
  const setCurrentProject = useAppStore((state) => state.setCurrentProject);

  useEffect(() => {
    setCurrentProject(projectId);
  }, [projectId, setCurrentProject]);

  const { data: projectResponse, isLoading, error } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: !!projectId,
  });

  if (isLoading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-muted-foreground">Loading project...</div>
      </div>
    );
  }

  if (error || !projectResponse?.success) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-destructive">
          {projectResponse?.error || "Failed to load project"}
        </div>
      </div>
    );
  }

  return <Workspace project={projectResponse.data} />;
}

