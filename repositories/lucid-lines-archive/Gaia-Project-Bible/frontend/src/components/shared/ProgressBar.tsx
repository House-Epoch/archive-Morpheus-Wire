import { cn } from "@/lib/utils"

interface ProgressBarProps {
  value: number
  max?: number
  className?: string
  showLabel?: boolean
  size?: "sm" | "md" | "lg"
}

export function ProgressBar({ 
  value, 
  max = 100, 
  className, 
  showLabel = false,
  size = "md" 
}: ProgressBarProps) {
  const percent = Math.min(100, Math.max(0, (value / max) * 100))
  
  const sizeClasses = {
    sm: "h-1",
    md: "h-2",
    lg: "h-3"
  }

  const getColorClass = () => {
    if (percent >= 80) return "bg-green-500"
    if (percent >= 50) return "bg-yellow-500"
    return "bg-primary"
  }

  return (
    <div className={cn("w-full", className)}>
      <div className={cn("w-full rounded-full bg-muted overflow-hidden", sizeClasses[size])}>
        <div
          className={cn("h-full transition-all duration-300", getColorClass())}
          style={{ width: `${percent}%` }}
        />
      </div>
      {showLabel && (
        <span className="text-xs text-muted-foreground mt-1">
          {Math.round(percent)}%
        </span>
      )}
    </div>
  )
}

