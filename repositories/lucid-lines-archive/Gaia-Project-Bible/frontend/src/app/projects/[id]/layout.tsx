"use client"

import { useEffect, useCallback } from "react"
import { useParams, useRouter, usePathname } from "next/navigation"
import { useAuth } from "@/components/providers/AuthProvider"
import { getProject } from "@/lib/api/projects"
import { getEntities } from "@/lib/api/entities"
import { getCascadeSummary } from "@/lib/api/cascades"
import { useProjectStore } from "@/stores/projectStore"
import { useEntityStore } from "@/stores/entityStore"
import { useCascadeStore } from "@/stores/cascadeStore"
import { AppLayout } from "@/components/layout/AppLayout"
import { PageLoader } from "@/components/shared/LoadingSpinner"

export default function ProjectLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const params = useParams()
  const router = useRouter()
  const pathname = usePathname()
  const { user, loading: authLoading } = useAuth()
  const projectId = params.id as string
  const { setCurrentProject, setLoading: setProjectLoading } = useProjectStore()
  const { setEntities, setLoading: setEntityLoading } = useEntityStore()
  const { setSummary } = useCascadeStore()

  // Redirect to login if not authenticated
  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/login")
    }
  }, [user, authLoading, router])

  const loadProjectData = useCallback(async () => {
    setProjectLoading(true)
    setEntityLoading(true)

    try {
      const [project, entities, cascadeSummary] = await Promise.all([
        getProject(projectId),
        getEntities(projectId),
        getCascadeSummary(projectId).catch(() => null)
      ])

      setCurrentProject(project)
      setEntities(entities)
      if (cascadeSummary) setSummary(cascadeSummary)
    } catch (error) {
      console.error("Failed to load project data:", error)
    } finally {
      setProjectLoading(false)
      setEntityLoading(false)
    }
  }, [projectId, setCurrentProject, setEntities, setSummary, setProjectLoading, setEntityLoading])

  // Load data on mount and when pathname changes (navigating between tabs)
  useEffect(() => {
    if (projectId && user) {
      loadProjectData()
    }
  }, [projectId, user, pathname, loadProjectData])

  // Show loader while checking auth
  if (authLoading) {
    return <PageLoader />
  }

  // Don't render if not authenticated (will redirect)
  if (!user) {
    return <PageLoader />
  }

  return (
    <AppLayout projectId={projectId} showSidebar={true}>
      {children}
    </AppLayout>
  )
}

