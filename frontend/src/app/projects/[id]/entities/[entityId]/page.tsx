"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import { getEntityWithFields } from "@/lib/api/entities"
import { inferAll, inferSection } from "@/lib/api/inference"
import { Entity } from "@/types/entity"
import { useEntityStore } from "@/stores/entityStore"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { ProgressBar } from "@/components/shared/ProgressBar"
import { StatusBadge } from "@/components/shared/StatusBadge"
import { TagBadge } from "@/components/shared/TagBadge"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { getTabsForCategory } from "@/lib/constants/categories"
import { EntityTabContent } from "@/components/entity/EntityTabContent"
import { FoundationPanel } from "@/components/entity/FoundationPanel"

export default function EntityDetailPage() {
  const params = useParams()
  const entityId = params.entityId as string
  const { setCurrentEntity, currentEntity } = useEntityStore()

  const [loading, setLoading] = useState(true)
  const [inferring, setInferring] = useState(false)
  const [inferringSection, setInferringSection] = useState<number | null>(null)
  const [activeTab, setActiveTab] = useState("1")
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadEntity()
  }, [entityId])

  const loadEntity = async () => {
    setLoading(true)
    try {
      const entity = await getEntityWithFields(entityId)
      setCurrentEntity(entity)
    } catch (error) {
      console.error("Failed to load entity:", error)
    } finally {
      setLoading(false)
    }
  }

  const handleInferAll = async () => {
    setInferring(true)
    setError(null)
    try {
      console.log("[EntityDetail] Starting infer all for:", entityId)
      const result = await inferAll(entityId)
      console.log("[EntityDetail] Infer all result:", result)
      await loadEntity() // Reload to get updated fields
    } catch (err) {
      console.error("[EntityDetail] Infer all failed:", err)
      setError(err instanceof Error ? err.message : "Inference failed")
    } finally {
      setInferring(false)
    }
  }

  const handleInferSection = async (tabNumber: number) => {
    setInferringSection(tabNumber)
    setError(null)
    try {
      console.log("[EntityDetail] Starting infer section:", tabNumber)
      const result = await inferSection(entityId, tabNumber)
      console.log("[EntityDetail] Infer section result:", result)
      await loadEntity() // Reload to get updated fields
    } catch (err) {
      console.error("[EntityDetail] Infer section failed:", err)
      setError(err instanceof Error ? err.message : "Inference failed")
    } finally {
      setInferringSection(null)
    }
  }

  if (loading || !currentEntity) {
    return <div className="p-8 flex justify-center"><LoadingSpinner /></div>
  }

  const tabs = getTabsForCategory(currentEntity.category_prefix)

  return (
    <div className="p-8">
      <div className="flex items-start justify-between mb-6">
        <div>
          <div className="flex items-center gap-3 mb-2">
            <h1 className="text-2xl font-bold">{currentEntity.name}</h1>
            <StatusBadge status={currentEntity.status} />
          </div>
          <TagBadge tag={currentEntity.tag} />
        </div>
        <div className="flex items-start gap-4">
          {currentEntity.foundation_complete && (
            <Button
              onClick={handleInferAll}
              disabled={inferring}
              variant="default"
            >
              {inferring ? (
                <>
                  <LoadingSpinner className="w-4 h-4 mr-2" />
                  Inferring All...
                </>
              ) : (
                "✨ Infer All Fields"
              )}
            </Button>
          )}
          <div className="text-right">
            <div className="text-sm text-muted-foreground mb-1">Completion</div>
            <div className="text-2xl font-bold">{Math.round((currentEntity.completion_percent || 0) * 100)}%</div>
            <ProgressBar value={(currentEntity.completion_percent || 0) * 100} className="w-32 mt-1" />
          </div>
        </div>
      </div>

      {error && (
        <div className="mb-4 p-4 bg-destructive/10 text-destructive rounded-lg">
          {error}
        </div>
      )}

      {!currentEntity.foundation_complete && (
        <FoundationPanel entity={currentEntity} onComplete={loadEntity} />
      )}

      {currentEntity.foundation_complete && (
        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList className="mb-4">
            {tabs.map((tab) => {
              const tabCompletion = currentEntity.tab_completion?.[tab.number]
              return (
                <TabsTrigger key={tab.number} value={String(tab.number)} className="gap-2">
                  {tab.label}
                  {tabCompletion && (
                    <span className={`text-xs ${tabCompletion.complete ? 'text-green-500' : 'text-muted-foreground'}`}>
                      {Math.round(tabCompletion.percent)}%
                    </span>
                  )}
                </TabsTrigger>
              )
            })}
          </TabsList>

          {tabs.map((tab) => (
            <TabsContent key={tab.number} value={String(tab.number)}>
              <EntityTabContent
                entity={currentEntity}
                tabNumber={tab.number}
                tabName={tab.name}
                onUpdate={loadEntity}
              />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </div>
  )
}

