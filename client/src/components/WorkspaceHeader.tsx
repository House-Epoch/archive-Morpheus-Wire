import React from 'react'
import { ArrowLeft, ChevronDown, Loader2, CheckCircle2, XCircle } from 'lucide-react'
import type { ProjectType, Job } from '../lib/api'
import { getScopeLabels } from '../lib/api'

interface WorkspaceHeaderProps {
  projectName: string
  labels: { cp3: string }
  projectType: ProjectType
  job: Job | null
  showTypeMenu: boolean
  showJobError: boolean
  onToggleTypeMenu: () => void
  onChangeProjectType: (type: ProjectType) => void
  onToggleJobError: () => void
  onDismissJob: () => void
  onNavigateBack: () => void
}

export default function WorkspaceHeader({
  projectName,
  labels,
  projectType,
  job,
  showTypeMenu,
  showJobError,
  onToggleTypeMenu,
  onChangeProjectType,
  onToggleJobError,
  onDismissJob,
  onNavigateBack,
}: WorkspaceHeaderProps) {
  const PROJECT_TYPES: ProjectType[] = ['series', 'feature', 'book']

  return (
    <header className="flex items-center justify-between px-3 sm:px-4 py-2 sm:py-3 border-b border-[#1a1a1a] shrink-0 min-w-0 gap-2">
      {/* Left: back button + project name */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          onClick={onNavigateBack}
          className="flex items-center gap-1.5 sm:gap-2 text-gray-400 hover:text-white transition-colors shrink-0"
        >
          <ArrowLeft className="w-4 h-4" />
          <span className="text-sm font-light text-gray-300 hidden sm:inline">Lucid Lines</span>
        </button>
        <h1 className="text-sm sm:text-base font-medium text-white truncate min-w-0">{projectName}</h1>
      </div>

      {/* Right: type switcher + job status + avatar */}
      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        {/* Project type switcher */}
        <div className="relative">
          <button
            onClick={onToggleTypeMenu}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg text-xs text-gray-400 hover:text-white hover:border-gray-600 transition-colors"
          >
            <span>{labels.cp3}</span>
            <ChevronDown className="w-3 h-3" />
          </button>
          {showTypeMenu && (
            <div className="absolute right-0 top-full mt-1 w-44 bg-[#1a1a1a] border border-[#2a2a2a] rounded-lg shadow-xl z-50 overflow-hidden">
              {PROJECT_TYPES.map((type) => {
                const l = getScopeLabels(type)
                return (
                  <button
                    key={type}
                    onClick={() => { onChangeProjectType(type); onToggleTypeMenu() }}
                    className={`w-full px-3 py-2 text-xs text-left transition-colors ${
                      projectType === type
                        ? 'text-green-400 bg-green-600/10'
                        : 'text-gray-400 hover:text-white hover:bg-[#2a2a2a]'
                    }`}
                  >
                    {l.cp3}
                    <span className="text-gray-600"> / {l.cp2} / {l.cp1}</span>
                  </button>
                )
              })}
            </div>
          )}
        </div>

        {/* Job running indicator */}
        {job && (job.status === 'pending' || job.status === 'running') && (
          <div className="flex items-center gap-1.5 px-2 py-1 bg-[#1a1a1a] border border-green-600/40 rounded text-xs text-green-400">
            <Loader2 className="w-3 h-3 animate-spin shrink-0" />
            <span>
              {job.stage ? job.stage.replace(/_/g, ' ') : 'updating…'}
              {job.progress > 0 ? ` ${job.progress}%` : ''}
            </span>
          </div>
        )}

        {/* Job completed / failed */}
        {job && (job.status === 'completed' || job.status === 'failed') && (
          <div className="relative">
            <div className="flex items-center gap-1.5 px-2 py-1 bg-[#1a1a1a] border border-[#2a2a2a] rounded text-xs">
              {job.status === 'completed' ? (
                <CheckCircle2 className="w-3 h-3 text-green-400 shrink-0" />
              ) : (
                <XCircle className="w-3 h-3 text-red-400 shrink-0" />
              )}
              <span className={job.status === 'completed' ? 'text-green-400' : 'text-red-400'}>
                {job.status === 'completed' ? 'updated' : 'failed'}
              </span>
              {job.status === 'failed' && job.error && (
                <button
                  onClick={onToggleJobError}
                  className="text-xs text-gray-500 hover:text-red-400 underline decoration-dotted ml-0.5 shrink-0 transition-colors"
                >
                  details
                </button>
              )}
              <button
                onClick={onDismissJob}
                className="text-[11px] text-gray-600 hover:text-gray-400 ml-0.5 shrink-0"
              >
                ✕
              </button>
            </div>
            {showJobError && job.error && (
              <div className="absolute right-0 top-full mt-1 z-50 w-80 p-3 bg-[#111] border border-red-900/50 rounded-lg shadow-xl">
                <p className="text-[11px] text-gray-400 font-medium mb-1">Job Error</p>
                <pre className="text-[11px] text-red-300 whitespace-pre-wrap break-all font-mono leading-relaxed">
                  {job.error}
                </pre>
                <button
                  onClick={onToggleJobError}
                  className="mt-2 text-[10px] text-gray-600 hover:text-gray-400"
                >
                  close
                </button>
              </div>
            )}
          </div>
        )}

        <div className="w-9 h-9 rounded-full bg-gray-700 border-2 border-green-500" />
      </div>
    </header>
  )
}
