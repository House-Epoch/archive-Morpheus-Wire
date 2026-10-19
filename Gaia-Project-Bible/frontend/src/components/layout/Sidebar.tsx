"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { cn } from "@/lib/utils"
import { CATEGORY_INFO, CATEGORY_ORDER } from "@/lib/constants/categories"
import { useProjectStore } from "@/stores/projectStore"
import { useEntityStore } from "@/stores/entityStore"
import { useCascadeStore } from "@/stores/cascadeStore"
import { Badge } from "@/components/ui/badge"

interface SidebarProps {
  projectId: string
}

export function Sidebar({ projectId }: SidebarProps) {
  const pathname = usePathname()
  const { currentProject } = useProjectStore()
  const { entitiesByCategory } = useEntityStore()
  const { summary } = useCascadeStore()

  const navItems = [
    { href: `/projects/${projectId}`, label: "Overview", icon: "📊" },
    { href: `/projects/${projectId}/input`, label: "Input", icon: "📝" },
    { href: `/projects/${projectId}/discovery`, label: "Discovery", icon: "🔍" },
    { href: `/projects/${projectId}/cascades`, label: "Cascades", icon: "🔔", badge: summary?.total_pending },
    { href: `/projects/${projectId}/export`, label: "Export", icon: "📤" },
  ]

  return (
    <aside className="w-64 border-r bg-muted/30 h-[calc(100vh-3.5rem)] overflow-y-auto">
      <div className="p-4">
        <h2 className="font-semibold text-lg truncate">
          {currentProject?.name || "Project"}
        </h2>
        <p className="text-xs text-muted-foreground mt-1">
          {currentProject?.entity_count || 0} entities
        </p>
      </div>

      <nav className="px-2">
        <div className="space-y-1">
          {navItems.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex items-center gap-2 rounded-md px-3 py-2 text-sm transition-colors",
                pathname === item.href
                  ? "bg-primary text-primary-foreground"
                  : "hover:bg-muted"
              )}
            >
              <span>{item.icon}</span>
              <span className="flex-1">{item.label}</span>
              {item.badge && item.badge > 0 && (
                <Badge variant="destructive" className="h-5 px-1.5 text-xs">
                  {item.badge}
                </Badge>
              )}
            </Link>
          ))}
        </div>

        <div className="mt-6">
          <h3 className="px-3 text-xs font-semibold text-muted-foreground uppercase tracking-wider">
            Entities
          </h3>
          <div className="mt-2 space-y-1">
            {CATEGORY_ORDER.map((prefix) => {
              const info = CATEGORY_INFO[prefix]
              const count = entitiesByCategory[prefix]?.length || 0
              const href = `/projects/${projectId}/entities?category=${prefix}`
              
              return (
                <Link
                  key={prefix}
                  href={href}
                  className={cn(
                    "flex items-center gap-2 rounded-md px-3 py-2 text-sm transition-colors",
                    pathname.includes(prefix.toLowerCase())
                      ? "bg-accent text-accent-foreground"
                      : "hover:bg-muted"
                  )}
                >
                  <span>{info.icon}</span>
                  <span className="flex-1">{info.label}</span>
                  <span className="text-xs text-muted-foreground">{count}</span>
                </Link>
              )
            })}
          </div>
        </div>
      </nav>
    </aside>
  )
}

