"use client"

import { useState } from "react"
import { useParams, useRouter } from "next/navigation"
import { extractEntities } from "@/lib/api/extraction"
import { useProjectStore } from "@/stores/projectStore"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"

export default function InputPage() {
  const params = useParams()
  const router = useRouter()
  const projectId = params.id as string
  const { currentProject } = useProjectStore()
  
  const [inputType, setInputType] = useState<"synopsis" | "script">("synopsis")
  const [inputText, setInputText] = useState("")
  const [extracting, setExtracting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleExtract = async () => {
    if (!inputText.trim()) return
    
    setExtracting(true)
    setError(null)
    
    try {
      await extractEntities(projectId, inputText, inputType)
      router.push(`/projects/${projectId}/discovery`)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction failed")
    } finally {
      setExtracting(false)
    }
  }

  const wordCount = inputText.trim().split(/\s+/).filter(Boolean).length

  return (
    <div className="p-8 max-w-4xl mx-auto">
      <div className="mb-8">
        <h1 className="text-2xl font-bold">Input Your Story</h1>
        <p className="text-muted-foreground mt-1">
          Paste your synopsis or script to extract entities and build your world bible
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Story Input</CardTitle>
          <CardDescription>
            The more detail you provide, the richer your world bible will be
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Tabs value={inputType} onValueChange={(v) => setInputType(v as "synopsis" | "script")}>
            <TabsList>
              <TabsTrigger value="synopsis">Synopsis</TabsTrigger>
              <TabsTrigger value="script">Script</TabsTrigger>
            </TabsList>
            <TabsContent value="synopsis" className="mt-4">
              <p className="text-sm text-muted-foreground mb-2">
                A narrative summary of your story, including characters, locations, and plot points.
              </p>
            </TabsContent>
            <TabsContent value="script" className="mt-4">
              <p className="text-sm text-muted-foreground mb-2">
                A screenplay or script format with scene headings, action, and dialogue.
              </p>
            </TabsContent>
          </Tabs>

          <Textarea
            placeholder={inputType === "synopsis" 
              ? "In a dystopian future where AI controls society, MAYA, a 28-year-old rebel hacker, discovers..."
              : "FADE IN:\n\nEXT. NEON CITY - NIGHT\n\nRain pours down on the crowded streets..."
            }
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            className="min-h-[400px] font-mono text-sm"
          />

          <div className="flex items-center justify-between">
            <div className="text-sm text-muted-foreground">
              {wordCount} words
              {wordCount < 100 && " (minimum 100 recommended)"}
            </div>
            <div className="flex gap-2">
              {error && (
                <p className="text-sm text-destructive">{error}</p>
              )}
              <Button
                onClick={handleExtract}
                disabled={extracting || wordCount < 10}
              >
                {extracting ? (
                  <>
                    <LoadingSpinner size="sm" className="mr-2" />
                    Extracting...
                  </>
                ) : (
                  "Extract Entities"
                )}
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {currentProject?.original_input && (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle className="text-base">Previous Input</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground line-clamp-3">
              {currentProject.original_input}
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

