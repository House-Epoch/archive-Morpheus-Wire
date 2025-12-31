"use client"

import { useProjectStore } from "@/stores/projectStore"
import { useEntityStore } from "@/stores/entityStore"
import { useCascadeStore } from "@/stores/cascadeStore"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ProgressBar } from "@/components/shared/ProgressBar"
import { StatusBadge } from "@/components/shared/StatusBadge"
import { CATEGORY_INFO, CATEGORY_ORDER } from "@/lib/constants/categories"
import Link from "next/link"
import { useParams } from "next/navigation"

export default function ProjectOverviewPage() {
  const params = useParams()
  const projectId = params.id as string
  const { currentProject, loading } = useProjectStore()
  const { entitiesByCategory } = useEntityStore()
  const { summary } = useCascadeStore()

  if (loading || !currentProject) {
    return <div className="p-8">Loading...</div>
  }

  return (
    <div className="p-8 space-y-8">
      <div>
        <h1 className="text-3xl font-bold">{currentProject.name}</h1>
        {currentProject.description && (
          <p className="text-muted-foreground mt-2">{currentProject.description}</p>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Overall Completion</CardDescription>
            <CardTitle className="text-2xl">{Math.round(currentProject.overall_completion)}%</CardTitle>
          </CardHeader>
          <CardContent>
            <ProgressBar value={currentProject.overall_completion} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Entities</CardDescription>
            <CardTitle className="text-2xl">{currentProject.entity_count}</CardTitle>
          </CardHeader>
          <CardContent>
            <StatusBadge status={currentProject.status} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Richness Score</CardDescription>
            <CardTitle className="text-2xl">{currentProject.richness_score}%</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground">Based on input detail</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Pending Cascades</CardDescription>
            <CardTitle className="text-2xl">{summary?.total_pending || 0}</CardTitle>
          </CardHeader>
          <CardContent>
            {summary && summary.total_pending > 0 && (
              <Link href={`/projects/${projectId}/cascades`} className="text-xs text-primary hover:underline">
                Review updates →
              </Link>
            )}
          </CardContent>
        </Card>
      </div>

      <div>
        <h2 className="text-xl font-semibold mb-4">Entities by Category</h2>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
          {CATEGORY_ORDER.map((prefix) => {
            const info = CATEGORY_INFO[prefix]
            const entities = entitiesByCategory[prefix] || []
            const avgCompletion = entities.length > 0
              ? entities.reduce((sum, e) => sum + e.completion_percent, 0) / entities.length
              : 0

            return (
              <Link key={prefix} href={`/projects/${projectId}/entities?category=${prefix}`}>
                <Card className="hover:border-primary transition-colors cursor-pointer">
                  <CardHeader className="pb-2">
                    <div className="flex items-center gap-2">
                      <span className="text-2xl">{info.icon}</span>
                      <CardTitle className="text-base">{info.label}</CardTitle>
                    </div>
                  </CardHeader>
                  <CardContent>
                    <div className="text-2xl font-bold">{entities.length}</div>
                    <ProgressBar value={avgCompletion} size="sm" className="mt-2" />
                    <p className="text-xs text-muted-foreground mt-1">{Math.round(avgCompletion)}% avg</p>
                  </CardContent>
                </Card>
              </Link>
            )
          })}
        </div>
      </div>

      {currentProject.world_config && Object.keys(currentProject.world_config).length > 0 && (
        <div>
          <h2 className="text-xl font-semibold mb-4">World Configuration</h2>
          <Card>
            <CardContent className="pt-6">
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {Object.entries(currentProject.world_config).map(([key, value]) => (
                  <div key={key}>
                    <p className="text-sm text-muted-foreground capitalize">{key.replace(/_/g, ' ')}</p>
                    <p className="font-medium">{Array.isArray(value) ? value.join(', ') : String(value)}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}

