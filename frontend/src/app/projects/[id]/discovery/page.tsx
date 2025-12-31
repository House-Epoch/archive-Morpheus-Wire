"use client"

import { useEffect, useState } from "react"
import { useParams, useRouter } from "next/navigation"
import { getPendingExtractions, acceptExtraction, rejectExtraction, acceptAllExtractions } from "@/lib/api/extraction"
import { ExtractedEntity } from "@/types/entity"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { EmptyState } from "@/components/shared/EmptyState"
import { getCategoryIcon, getCategoryLabel } from "@/lib/constants/categories"

export default function DiscoveryPage() {
  const params = useParams()
  const router = useRouter()
  const projectId = params.id as string
  
  const [entities, setEntities] = useState<ExtractedEntity[]>([])
  const [loading, setLoading] = useState(true)
  const [processing, setProcessing] = useState<string | null>(null)

  useEffect(() => {
    loadPending()
  }, [projectId])

  const loadPending = async () => {
    try {
      const data = await getPendingExtractions(projectId)
      setEntities(data)
    } catch (error) {
      console.error("Failed to load extractions:", error)
    } finally {
      setLoading(false)
    }
  }

  const handleAccept = async (id: string) => {
    setProcessing(id)
    try {
      await acceptExtraction(id, projectId)
      setEntities(entities.filter(e => e.id !== id))
    } catch (error) {
      console.error("Failed to accept:", error)
    } finally {
      setProcessing(null)
    }
  }

  const handleReject = async (id: string) => {
    setProcessing(id)
    try {
      await rejectExtraction(id, projectId)
      setEntities(entities.filter(e => e.id !== id))
    } catch (error) {
      console.error("Failed to reject:", error)
    } finally {
      setProcessing(null)
    }
  }

  const handleAcceptAll = async () => {
    setProcessing("all")
    try {
      await acceptAllExtractions(projectId)
      setEntities([])
      router.push(`/projects/${projectId}`)
    } catch (error) {
      console.error("Failed to accept all:", error)
    } finally {
      setProcessing(null)
    }
  }

  if (loading) return <div className="p-8"><LoadingSpinner /></div>

  if (entities.length === 0) {
    return (
      <div className="p-8">
        <EmptyState
          icon="✅"
          title="All entities reviewed"
          description="No pending extractions to review"
          action={<Button onClick={() => router.push(`/projects/${projectId}`)}>Go to Overview</Button>}
        />
      </div>
    )
  }

  const byCategory = entities.reduce((acc, e) => {
    if (!acc[e.category_prefix]) acc[e.category_prefix] = []
    acc[e.category_prefix].push(e)
    return acc
  }, {} as Record<string, ExtractedEntity[]>)

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold">Entity Discovery</h1>
          <p className="text-muted-foreground mt-1">
            Review and confirm extracted entities ({entities.length} pending)
          </p>
        </div>
        <Button onClick={handleAcceptAll} disabled={processing === "all"}>
          {processing === "all" ? "Processing..." : "Accept All"}
        </Button>
      </div>

      <div className="space-y-8">
        {Object.entries(byCategory).map(([prefix, items]) => (
          <div key={prefix}>
            <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
              <span>{getCategoryIcon(prefix)}</span>
              {getCategoryLabel(prefix)} ({items.length})
            </h2>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {items.map((entity) => (
                <Card key={entity.id}>
                  <CardHeader className="pb-2">
                    <div className="flex items-start justify-between">
                      <CardTitle className="text-base">{entity.suggested_name}</CardTitle>
                      <Badge variant={entity.confidence_tier === "explicit" ? "default" : "secondary"}>
                        {entity.confidence_tier}
                      </Badge>
                    </div>
                    <CardDescription className="font-mono text-xs">{entity.suggested_tag}</CardDescription>
                  </CardHeader>
                  <CardContent>
                    {entity.description && (
                      <p className="text-sm text-muted-foreground mb-2 line-clamp-3">
                        {entity.description}
                      </p>
                    )}
                    {entity.source_quote && (
                      <p className="text-xs text-muted-foreground mb-4 line-clamp-2 italic">
                        &quot;{entity.source_quote}&quot;
                      </p>
                    )}
                    {entity.relationships && entity.relationships.length > 0 && (
                      <div className="mb-4">
                        <p className="text-xs font-medium mb-1">Relationships:</p>
                        <div className="flex flex-wrap gap-1">
                          {entity.relationships.slice(0, 3).map((rel, i) => (
                            <Badge key={i} variant="outline" className="text-xs font-mono">
                              {rel}
                            </Badge>
                          ))}
                          {entity.relationships.length > 3 && (
                            <Badge variant="outline" className="text-xs">
                              +{entity.relationships.length - 3} more
                            </Badge>
                          )}
                        </div>
                      </div>
                    )}
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => handleAccept(entity.id)} disabled={processing === entity.id}>
                        Accept
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => handleReject(entity.id)} disabled={processing === entity.id}>
                        Reject
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

