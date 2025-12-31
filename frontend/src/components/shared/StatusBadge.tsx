import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"

interface StatusBadgeProps {
  status: string
  className?: string
}

const statusConfig: Record<string, { label: string; variant: "default" | "secondary" | "destructive" | "outline" | "success" | "warning" }> = {
  pending: { label: "Pending", variant: "secondary" },
  foundation: { label: "Foundation", variant: "warning" },
  building: { label: "Building", variant: "default" },
  complete: { label: "Complete", variant: "success" },
  needs_review: { label: "Needs Review", variant: "destructive" },
  input: { label: "Input", variant: "secondary" },
  extracting: { label: "Extracting", variant: "warning" },
  discovery: { label: "Discovery", variant: "default" },
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const config = statusConfig[status] || { label: status, variant: "outline" as const }

  return (
    <Badge variant={config.variant} className={cn(className)}>
      {config.label}
    </Badge>
  )
}

