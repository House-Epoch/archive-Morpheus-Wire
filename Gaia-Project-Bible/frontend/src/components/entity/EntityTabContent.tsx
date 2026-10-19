"use client"

import { useState } from "react"
import { Entity, FieldValue } from "@/types/entity"
import { updateField } from "@/lib/api/fields"
import { inferSection, inferField } from "@/lib/api/inference"
import { getFieldsForTab } from "@/lib/constants/categories"
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { useInferenceStore } from "@/stores/inferenceStore"

interface EntityTabContentProps {
  entity: Entity
  tabNumber: number
  tabName: string
  onUpdate: () => void
}

export function EntityTabContent({ entity, tabNumber, tabName, onUpdate }: EntityTabContentProps) {
  const [saving, setSaving] = useState<string | null>(null)
  const [inferringField, setInferringField] = useState<string | null>(null)
  const [editValues, setEditValues] = useState<Record<string, string>>({})
  const { isInferring, startInference, completeInference, setError } = useInferenceStore()

  const tabFields = entity.fields?.[tabNumber] || {}
  const fieldDefinitions = getFieldsForTab(entity.category_prefix, tabNumber)

  const handleFieldChange = (fieldPath: string, value: string) => {
    setEditValues(prev => ({ ...prev, [fieldPath]: value }))
  }

  const handleFieldSave = async (fieldPath: string) => {
    const value = editValues[fieldPath]
    if (value === undefined) return

    setSaving(fieldPath)
    try {
      await updateField(entity.id, tabNumber, fieldPath, value)
      setEditValues(prev => {
        const next = { ...prev }
        delete next[fieldPath]
        return next
      })
      onUpdate()
    } catch (error) {
      console.error("Failed to save field:", error)
    } finally {
      setSaving(null)
    }
  }

  const handleInferField = async (fieldPath: string) => {
    setInferringField(fieldPath)
    try {
      await inferField(entity.id, tabNumber, fieldPath)
      onUpdate()
    } catch (error) {
      console.error("Failed to infer field:", error)
    } finally {
      setInferringField(null)
    }
  }

  const handleInferAll = async () => {
    console.log("[EntityTabContent] handleInferAll called for tab:", tabNumber)
    console.log("[EntityTabContent] Field definitions:", fieldDefinitions.map(f => f.path))
    startInference("section", tabNumber)
    try {
      const result = await inferSection(entity.id, tabNumber)
      console.log("[EntityTabContent] inferSection result:", result)
      onUpdate()
    } catch (error) {
      console.error("[EntityTabContent] inferSection error:", error)
      setError(error instanceof Error ? error.message : "Inference failed")
    } finally {
      completeInference()
    }
  }

  const getSourceBadge = (source: FieldValue["source"]) => {
    const variants: Record<string, "default" | "secondary" | "outline" | "success" | "warning"> = {
      extracted: "default",
      ai_generated: "secondary",
      user_edited: "success",
      inherited: "warning",
      empty: "outline"
    }
    return <Badge variant={variants[source] || "outline"} className="text-xs">{source}</Badge>
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold capitalize">{tabName}</h2>
        <Button onClick={handleInferAll} disabled={isInferring} variant="default" size="sm">
          {isInferring ? <><LoadingSpinner size="sm" className="mr-2" /> Inferring...</> : "✨ Infer All Fields"}
        </Button>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {fieldDefinitions.map((fieldDef) => {
          const fieldData = tabFields[fieldDef.path]
          const currentValue = editValues[fieldDef.path] ?? fieldData?.field_value ?? ""
          const hasChanges = editValues[fieldDef.path] !== undefined &&
            editValues[fieldDef.path] !== (fieldData?.field_value ?? "")
          const isEmpty = !fieldData?.field_value

          return (
            <Card key={fieldDef.path} className={isEmpty ? "border-dashed" : ""}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">{fieldDef.label}</CardTitle>
                  <div className="flex items-center gap-2">
                    {fieldData && getSourceBadge(fieldData.source)}
                    {fieldData?.stale && <Badge variant="destructive" className="text-xs">Stale</Badge>}
                  </div>
                </div>
                {fieldDef.description && (
                  <CardDescription className="text-xs">{fieldDef.description}</CardDescription>
                )}
              </CardHeader>
              <CardContent className="space-y-3">
                <Textarea
                  value={currentValue}
                  onChange={(e) => handleFieldChange(fieldDef.path, e.target.value)}
                  placeholder={isEmpty ? "Click 'Infer' to generate content..." : ""}
                  className="min-h-[100px] resize-none"
                />
                <div className="flex justify-between items-center">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleInferField(fieldDef.path)}
                    disabled={inferringField === fieldDef.path || isInferring}
                  >
                    {inferringField === fieldDef.path ? (
                      <><LoadingSpinner size="sm" className="mr-1" /> Inferring...</>
                    ) : (
                      "✨ Infer"
                    )}
                  </Button>
                  {hasChanges && (
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setEditValues(prev => {
                          const n = {...prev};
                          delete n[fieldDef.path];
                          return n
                        })}
                      >
                        Cancel
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => handleFieldSave(fieldDef.path)}
                        disabled={saving === fieldDef.path}
                      >
                        {saving === fieldDef.path ? "Saving..." : "Save"}
                      </Button>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          )
        })}
      </div>
    </div>
  )
}

