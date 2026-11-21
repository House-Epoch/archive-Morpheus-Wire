"use client"

import { useSearchParams } from "next/navigation"
import Link from "next/link"
import { useParams } from "next/navigation"
import { useEntityStore } from "@/stores/entityStore"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { ProgressBar } from "@/components/shared/ProgressBar"
import { StatusBadge } from "@/components/shared/StatusBadge"
import { TagBadge } from "@/components/shared/TagBadge"
import { EmptyState } from "@/components/shared/EmptyState"
import { CATEGORY_INFO, CATEGORY_ORDER } from "@/lib/constants/categories"

export default function EntitiesPage() {
  const params = useParams()
  const searchParams = useSearchParams()
  const projectId = params.id as string
  const categoryFilter = searchParams.get("category")
  
  const { entities, entitiesByCategory, loading } = useEntityStore()

  const displayEntities = categoryFilter 
    ? entitiesByCategory[categoryFilter] || []
    : entities

  const currentCategory = categoryFilter ? CATEGORY_INFO[categoryFilter] : null

  if (loading) {
    return <div className="p-8">Loading...</div>
  }

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            {currentCategory && <span className="text-3xl">{currentCategory.icon}</span>}
            {currentCategory ? currentCategory.label : "All Entities"}
          </h1>
          <p className="text-muted-foreground mt-1">
            {displayEntities.length} entities
          </p>
        </div>
        <div className="flex gap-2">
          {categoryFilter && (
            <Link href={`/projects/${projectId}/entities`}>
              <Button variant="outline">View All</Button>
            </Link>
          )}
        </div>
      </div>

      {!categoryFilter && (
        <div className="flex flex-wrap gap-2 mb-6">
          {CATEGORY_ORDER.map((prefix) => {
            const info = CATEGORY_INFO[prefix]
            const count = entitiesByCategory[prefix]?.length || 0
            return (
              <Link key={prefix} href={`/projects/${projectId}/entities?category=${prefix}`}>
                <Button variant="outline" size="sm" className="gap-1">
                  <span>{info.icon}</span>
                  {info.label}
                  <span className="text-muted-foreground">({count})</span>
                </Button>
              </Link>
            )
          })}
        </div>
      )}

      {displayEntities.length === 0 ? (
        <EmptyState
          icon={currentCategory?.icon || "📦"}
          title={`No ${currentCategory?.label.toLowerCase() || "entities"} yet`}
          description="Extract entities from your input or add them manually"
          action={
            <Link href={`/projects/${projectId}/input`}>
              <Button>Add Input</Button>
            </Link>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {displayEntities.map((entity) => (
            <Link key={entity.id} href={`/projects/${projectId}/entities/${entity.id}`}>
              <Card className="hover:border-primary transition-colors cursor-pointer h-full">
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between">
                    <CardTitle className="text-lg">{entity.name}</CardTitle>
                    <StatusBadge status={entity.status} />
                  </div>
                  <TagBadge tag={entity.tag} />
                </CardHeader>
                <CardContent>
                  <div className="space-y-2">
                    <div className="flex justify-between text-sm">
                      <span className="text-muted-foreground">Completion</span>
                      <span>{Math.round(entity.completion_percent)}%</span>
                    </div>
                    <ProgressBar value={entity.completion_percent} />
                    {entity.role && (
                      <p className="text-sm text-muted-foreground pt-2 line-clamp-1">
                        {entity.role}
                      </p>
                    )}
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

