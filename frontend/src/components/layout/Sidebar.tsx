"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { clsx } from "clsx";

interface SidebarItem {
  icon: string;
  label: string;
  href: string;
  badge?: number;
}

interface SidebarProps {
  items?: SidebarItem[];
  collapsed?: boolean;
}

const DEFAULT_ITEMS: SidebarItem[] = [
  { icon: "📊", label: "Dashboard", href: "/dashboard" },
  { icon: "📖", label: "Stories", href: "/stories" },
  { icon: "💡", label: "Pitches", href: "/pitches" },
  { icon: "🔧", label: "Debug", href: "/debug" },
];

export function Sidebar({ items = DEFAULT_ITEMS, collapsed = false }: SidebarProps) {
  const pathname = usePathname();

  return (
    <aside
      className={clsx(
        "h-screen bg-[var(--card)] border-r border-[var(--border)] flex flex-col",
        collapsed ? "w-16" : "w-56"
      )}
    >
      {/* Logo */}
      <div className="p-4 border-b border-[var(--border)]">
        <Link href="/" className="flex items-center gap-2">
          <span className="glyph text-2xl text-[var(--primary)]">◉</span>
          {!collapsed && <span className="font-bold">Morpheus</span>}
        </Link>
      </div>

      {/* Navigation */}
      <nav className="flex-1 p-2 space-y-1">
        {items.map((item) => {
          const isActive = pathname === item.href || pathname.startsWith(item.href + "/");
          return (
            <Link
              key={item.href}
              href={item.href}
              className={clsx(
                "flex items-center gap-3 px-3 py-2 rounded-lg transition-colors",
                isActive
                  ? "bg-[var(--primary)]/10 text-[var(--primary)]"
                  : "hover:bg-[var(--border)]/50 text-[var(--muted)]"
              )}
            >
              <span className="text-lg">{item.icon}</span>
              {!collapsed && (
                <>
                  <span className="flex-1">{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="px-2 py-0.5 text-xs bg-[var(--primary)] text-white rounded-full">
                      {item.badge}
                    </span>
                  )}
                </>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Settings at bottom */}
      <div className="p-2 border-t border-[var(--border)]">
        <Link
          href="/settings"
          className="flex items-center gap-3 px-3 py-2 rounded-lg hover:bg-[var(--border)]/50 text-[var(--muted)] transition-colors"
        >
          <span className="text-lg">⚙️</span>
          {!collapsed && <span>Settings</span>}
        </Link>
      </div>
    </aside>
  );
}

export function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 overflow-auto">{children}</main>
    </div>
  );
}

