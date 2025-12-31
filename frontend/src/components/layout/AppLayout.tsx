"use client"

import { ReactNode } from "react"
import { Header } from "./Header"
import { Sidebar } from "./Sidebar"

interface AppLayoutProps {
  children: ReactNode
  projectId?: string
  showSidebar?: boolean
}

export function AppLayout({ children, projectId, showSidebar = true }: AppLayoutProps) {
  return (
    <div className="min-h-screen bg-background">
      <Header />
      <div className="flex">
        {showSidebar && projectId && <Sidebar projectId={projectId} />}
        <main className="flex-1 overflow-auto">
          {children}
        </main>
      </div>
    </div>
  )
}

