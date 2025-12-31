import { cn } from "@/lib/utils"
import { getCategoryIcon } from "@/lib/constants/categories"

interface TagBadgeProps {
  tag: string
  className?: string
  showIcon?: boolean
}

export function TagBadge({ tag, className, showIcon = true }: TagBadgeProps) {
  const prefix = tag.split('_')[0] + '_'
  const icon = getCategoryIcon(prefix)

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded bg-muted px-2 py-0.5 text-xs font-mono text-muted-foreground",
        className
      )}
    >
      {showIcon && <span>{icon}</span>}
      {tag}
    </span>
  )
}

