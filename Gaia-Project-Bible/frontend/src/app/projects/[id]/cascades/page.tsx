"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import Link from "next/link"
import { getPendingCascades, applyCascadeAction, applyBulkCascadeAction } from "@/lib/api/cascades"
import { CascadeNotification } from "@/types/cascade"
import { useCascadeStore } from "@/stores/cascadeStore"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { EmptyState } from "@/components/shared/EmptyState"
import { TagBadge } from "@/components/shared/TagBadge"

export default function CascadesPage() {
  const params = useParams()
  const projectId = params.id as string
  const { setNotifications, dismissNotification } = useCascadeStore()
  
  const [cascades, setCascades] = useState<CascadeNotification[]>([])
  const [loading, setLoading] = useState(true)
  const [processing, setProcessing] = useState<string | null>(null)

  useEffect(() => {
    loadCascades()
  }, [projectId])

  const loadCascades = async () => {
    try {
      const data = await getPendingCascades(projectId)
      setCascades(data)
      setNotifications(data)
    } catch (error) {
      console.error("Failed to load cascades:", error)
    } finally {
      setLoading(false)
    }
  }

  const handleAction = async (id: string, action: "apply" | "dismiss") => {
    setProcessing(id)
    try {
      await applyCascadeAction({ notification_id: id, action })
      setCascades(cascades.filter(c => c.id !== id))
      dismissNotification(id)
    } catch (error) {
      console.error("Failed to process cascade:", error)
    } finally {
      setProcessing(null)
    }
  }

  const handleBulkAction = async (action: "apply" | "dismiss") => {
    setProcessing("bulk")
    try {
      await applyBulkCascadeAction({
        notification_ids: cascades.map(c => c.id),
        action
      })
      setCascades([])
    } catch (error) {
      console.error("Failed to process bulk action:", error)
    } finally {
      setProcessing(null)
    }
  }

  if (loading) return <div className="p-8"><LoadingSpinner /></div>

  if (cascades.length === 0) {
    return (
      <div className="p-8">
        <EmptyState
          icon="✅"
          title="No pending cascades"
          description="All entity relationships are up to date"
          action={<Link href={`/projects/${projectId}`}><Button>Back to Overview</Button></Link>}
        />
      </div>
    )
  }

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold">Cascade Updates</h1>
          <p className="text-muted-foreground mt-1">
            {cascades.length} pending updates from entity changes
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => handleBulkAction("dismiss")} disabled={processing === "bulk"}>
            Dismiss All
          </Button>
          <Button onClick={() => handleBulkAction("apply")} disabled={processing === "bulk"}>
            Apply All
          </Button>
        </div>
      </div>

      <div className="space-y-4">
        {cascades.map((cascade) => (
          <Card key={cascade.id} className={cascade.weight > 0.7 ? "border-warning" : ""}>
            <CardHeader className="pb-2">
              <div className="flex items-start justify-between">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <TagBadge tag={cascade.trigger_entity_tag} />
                    →
                    <TagBadge tag={cascade.affected_entity_tag} />
                  </CardTitle>
                  <CardDescription className="mt-1">
                    Change in <code className="text-xs bg-muted px-1 rounded">{cascade.trigger_field_path}</code>
                    {" affects "}
                    <code className="text-xs bg-muted px-1 rounded">{cascade.affected_field_path}</code>
                  </CardDescription>
                </div>
                <Badge variant={cascade.weight > 0.7 ? "warning" : "secondary"}>
                  {Math.round(cascade.weight * 100)}% relevance
                </Badge>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid gap-4 md:grid-cols-2 mb-4">
                <div>
                  <p className="text-xs text-muted-foreground mb-1">Previous Value</p>
                  <p className="text-sm bg-muted p-2 rounded line-clamp-2">{cascade.trigger_old_value || "—"}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground mb-1">New Value</p>
                  <p className="text-sm bg-muted p-2 rounded line-clamp-2">{cascade.trigger_new_value || "—"}</p>
                </div>
              </div>
              <div className="mb-4">
                <p className="text-xs text-muted-foreground mb-1">Suggested Action</p>
                <p className="text-sm">{cascade.suggested_action}</p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => handleAction(cascade.id, "apply")} disabled={processing === cascade.id}>
                  Apply
                </Button>
                <Button size="sm" variant="outline" onClick={() => handleAction(cascade.id, "dismiss")} disabled={processing === cascade.id}>
                  Dismiss
                </Button>
                <Link href={`/projects/${projectId}/entities/${cascade.affected_entity_id}`}>
                  <Button size="sm" variant="ghost">View Entity</Button>
                </Link>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}

