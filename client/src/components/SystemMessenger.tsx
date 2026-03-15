import React, { useState, useEffect } from 'react'
import { Sparkles, X } from 'lucide-react'
import { type ChangelogEntry } from '../lib/changelog'
import type { RerunStage } from '../lib/api'

interface SystemMessengerProps {
  projectId: string
  entries: ChangelogEntry[]
  onApply: (stages: RerunStage[]) => void
}

export default function SystemMessenger({ projectId, entries, onApply }: SystemMessengerProps) {
  const storageKey = `ll-dismissed-${projectId}`
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    const raw = localStorage.getItem(storageKey)
    if (!raw) return
    try {
      const data = JSON.parse(raw) as { versions: string[] }
      const allDismissed = entries.every((e) => data.versions.includes(e.version))
      if (allDismissed) setDismissed(true)
    } catch {
      // ignore
    }
  }, [storageKey, entries])

  if (dismissed || entries.length === 0) return null

  function handleDismiss() {
    const versions = entries.map((e) => e.version)
    localStorage.setItem(storageKey, JSON.stringify({ versions }))
    setDismissed(true)
  }

  function handleApply() {
    const stages = [...new Set(entries.flatMap((e) => e.stages))]
    if (stages.length > 0) onApply(stages)
    handleDismiss()
  }

  return (
    <div className="mx-6 mt-3 bg-[#111] border border-[#2a2a2a] rounded-lg overflow-hidden animate-in slide-in-from-top-2 duration-300">
      <div className="flex items-start gap-3 p-3 border-l-4 border-green-500">
        <Sparkles className="w-4 h-4 text-green-400 mt-0.5 shrink-0" />
        <div className="flex-1 min-w-0">
          <p className="text-xs font-medium text-white mb-1.5">New features available</p>
          <div className="space-y-1">
            {entries.map((entry) => (
              <p key={entry.version} className="text-xs text-gray-400">
                <span className="text-green-400 font-mono mr-1.5">v{entry.version}</span>
                <span className="text-gray-300">{entry.title}</span>
                <span className="text-gray-600 mx-1">—</span>
                {entry.description}
              </p>
            ))}
          </div>
          {entries.some((e) => e.stages.length > 0) && (
            <button
              onClick={handleApply}
              className="mt-2 px-3 py-1 bg-green-600 hover:bg-green-500 rounded text-xs font-medium text-white transition-colors"
            >
              Apply Now
            </button>
          )}
        </div>
        <button
          onClick={handleDismiss}
          className="text-gray-600 hover:text-gray-400 transition-colors shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  )
}
