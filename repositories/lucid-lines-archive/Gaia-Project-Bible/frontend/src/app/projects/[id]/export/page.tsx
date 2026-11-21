"use client"

import { useState } from "react"
import { useParams } from "next/navigation"
import { previewExport, downloadExport, ExportFormat, ExportSubset } from "@/lib/api/export"
import { useProjectStore } from "@/stores/projectStore"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Label } from "@/components/ui/label"
import { LoadingSpinner } from "@/components/shared/LoadingSpinner"
import { CATEGORY_INFO, CATEGORY_ORDER } from "@/lib/constants/categories"

export default function ExportPage() {
  const params = useParams()
  const projectId = params.id as string
  const { currentProject } = useProjectStore()
  
  const [format, setFormat] = useState<ExportFormat>("json")
  const [subset, setSubset] = useState<ExportSubset>("all")
  const [category, setCategory] = useState<string>("")
  const [preview, setPreview] = useState<{ entity_count: number; incomplete_count: number; preview_content: string; estimated_size: string } | null>(null)
  const [loading, setLoading] = useState(false)
  const [downloading, setDownloading] = useState(false)

  const handlePreview = async () => {
    setLoading(true)
    try {
      const result = await previewExport({
        project_id: projectId,
        format,
        subset,
        category_prefix: subset === "category" ? category : undefined
      })
      setPreview(result)
    } catch (error) {
      console.error("Preview failed:", error)
    } finally {
      setLoading(false)
    }
  }

  const handleDownload = async () => {
    setDownloading(true)
    try {
      const blob = await downloadExport({
        project_id: projectId,
        format,
        subset,
        category_prefix: subset === "category" ? category : undefined
      })
      
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `${currentProject?.name || "export"}.${format}`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (error) {
      console.error("Download failed:", error)
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="p-8 max-w-4xl">
      <div className="mb-8">
        <h1 className="text-2xl font-bold">Export World Bible</h1>
        <p className="text-muted-foreground mt-1">
          Download your world bible in various formats
        </p>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Export Options</CardTitle>
            <CardDescription>Configure your export settings</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <Label>Format</Label>
              <Select value={format} onValueChange={(v) => setFormat(v as ExportFormat)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="json">JSON</SelectItem>
                  <SelectItem value="markdown">Markdown</SelectItem>
                  <SelectItem value="pdf">PDF</SelectItem>
                  <SelectItem value="csv">CSV</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label>Subset</Label>
              <Select value={subset} onValueChange={(v) => setSubset(v as ExportSubset)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Entities</SelectItem>
                  <SelectItem value="category">By Category</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {subset === "category" && (
              <div className="space-y-2">
                <Label>Category</Label>
                <Select value={category} onValueChange={setCategory}>
                  <SelectTrigger><SelectValue placeholder="Select category" /></SelectTrigger>
                  <SelectContent>
                    {CATEGORY_ORDER.map((prefix) => (
                      <SelectItem key={prefix} value={prefix}>
                        {CATEGORY_INFO[prefix].icon} {CATEGORY_INFO[prefix].label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}

            <div className="flex gap-2 pt-4">
              <Button variant="outline" onClick={handlePreview} disabled={loading}>
                {loading ? <LoadingSpinner size="sm" /> : "Preview"}
              </Button>
              <Button onClick={handleDownload} disabled={downloading || (subset === "category" && !category)}>
                {downloading ? <><LoadingSpinner size="sm" className="mr-2" /> Downloading...</> : "Download"}
              </Button>
            </div>
          </CardContent>
        </Card>

        {preview && (
          <Card>
            <CardHeader>
              <CardTitle>Preview</CardTitle>
              <CardDescription>
                {preview.entity_count} entities ({preview.incomplete_count} incomplete) • {preview.estimated_size}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <pre className="text-xs bg-muted p-4 rounded overflow-auto max-h-64">
                {preview.preview_content}
              </pre>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}

