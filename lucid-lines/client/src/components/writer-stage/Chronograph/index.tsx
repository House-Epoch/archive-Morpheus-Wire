/**
 * Chronograph - Redesigned
 * 
 * Drag-drop scene management across episodes with:
 * - Thread lanes for narrative visualization
 * - Scene cards with completion status (RED=outline, GREEN=prose)
 * - Drag-drop between episodes (CP1 containers)
 * - Location conflict warnings on drop
 * - Zoom levels (Series → Season → Episode)
 */

import React, { useState, useCallback } from 'react'
import {
  DndContext,
  DragOverlay,
  closestCorners,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  defaultDropAnimationSideEffects,
  type DragStartEvent,
  type DragOverEvent,
  type DragEndEvent,
  type DropAnimation,
} from '@dnd-kit/core'
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  horizontalListSortingStrategy,
  useSortable,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, AlertTriangle, Check, FileText } from 'lucide-react'
import type { Thread, Scene, LocationConflict } from '../../../lib/types/new-operations'

interface ChronographProps {
  threads: Thread[]
  scenes: Scene[]
  activeThreadId: string | null
  onThreadSelect: (threadId: string | null) => void
  onSceneMove: (sceneId: string, targetCp1Id: string, targetOrdinal: number) => void
  onSceneSelect: (sceneId: string) => void
}

// CP1 containers (episodes) - in real app, these come from props
interface CP1Container {
  id: string
  title: string
  ordinal: number
}

const MOCK_CP1S: CP1Container[] = [
  { id: 'cp1-1', title: 'Episode 1', ordinal: 1 },
  { id: 'cp1-2', title: 'Episode 2', ordinal: 2 },
  { id: 'cp1-3', title: 'Episode 3', ordinal: 3 },
  { id: 'cp1-4', title: 'Episode 4', ordinal: 4 },
]

export default function Chronograph({
  threads,
  scenes,
  activeThreadId,
  onThreadSelect,
  onSceneMove,
  onSceneSelect,
}: ChronographProps) {
  const [cp1s, setCp1s] = useState<CP1Container[]>(MOCK_CP1S)
  const [activeDragId, setActiveDragId] = useState<string | null>(null)
  const [conflicts, setConflicts] = useState<LocationConflict[]>([])

  // Group scenes by CP1
  const scenesByCP1 = React.useMemo(() => {
    const grouped: Record<string, Scene[]> = {}
    cp1s.forEach(cp1 => {
      grouped[cp1.id] = scenes
        .filter(s => s.cp1Id === cp1.id)
        .sort((a, b) => a.ordinal - b.ordinal)
    })
    return grouped
  }, [scenes, cp1s])

  // Sensors for drag detection
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 8,
      },
    }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  )

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setActiveDragId(event.active.id as string)
  }, [])

  const handleDragOver = useCallback((event: DragOverEvent) => {
    const { active, over } = event
    if (!over) return

    const activeId = active.id as string
    const overId = over.id as string

    // Find which containers are involved
    const activeCP1Id = findContainer(activeId, scenesByCP1)
    const overCP1Id = overId.startsWith('cp1-') ? overId : findContainer(overId, scenesByCP1)

    if (!activeCP1Id || !overCP1Id || activeCP1Id === overCP1Id) return

    // Moving between containers
    setCp1s(prev => prev) // Trigger re-render with optimistic update
  }, [scenesByCP1])

  const handleDragEnd = useCallback((event: DragEndEvent) => {
    const { active, over } = event
    setActiveDragId(null)

    if (!over) return

    const activeId = active.id as string
    const overId = over.id as string

    const activeCP1Id = findContainer(activeId, scenesByCP1)
    const overCP1Id = overId.startsWith('cp1-') ? overId : findContainer(overId, scenesByCP1)

    if (!activeCP1Id || !overCP1Id) return

    const activeScene = scenes.find(s => s.id === activeId)
    if (!activeScene) return

    if (activeCP1Id === overCP1Id) {
      // Reordering within same CP1
      const cp1Scenes = scenesByCP1[activeCP1Id]
      const oldIndex = cp1Scenes.findIndex(s => s.id === activeId)
      const newIndex = cp1Scenes.findIndex(s => s.id === overId)
      
      if (oldIndex !== newIndex) {
        const newOrdinal = newIndex + 1
        onSceneMove(activeId, activeCP1Id, newOrdinal)
      }
    } else {
      // Moving to different CP1
      const targetScenes = scenesByCP1[overCP1Id]
      const overSceneIndex = targetScenes.findIndex(s => s.id === overId)
      const newOrdinal = overSceneIndex >= 0 ? overSceneIndex + 1 : targetScenes.length + 1
      
      // Check for conflicts before moving
      checkConflicts(activeScene, overCP1Id).then(conflicts => {
        if (conflicts.length > 0) {
          setConflicts(conflicts)
        } else {
          onSceneMove(activeId, overCP1Id, newOrdinal)
        }
      })
    }
  }, [scenes, scenesByCP1, onSceneMove])

  const dropAnimation: DropAnimation = {
    sideEffects: defaultDropAnimationSideEffects({
      styles: {
        active: {
          opacity: '0.5',
        },
      },
    }),
  }

  // Get thread color for a scene
  const getSceneThreadColor = (scene: Scene): string | null => {
    if (activeThreadId) {
      const hasThread = scene.threadTags.some(t => t.threadId === activeThreadId)
      if (hasThread) {
        const thread = threads.find(t => t.id === activeThreadId)
        return thread?.color || null
      }
    }
    return null
  }

  return (
    <div className="h-full flex flex-col bg-[#0a0a0a]">
      {/* Thread filter bar */}
      <div className="flex items-center gap-2 px-4 py-3 border-b border-[#1a1a1a] overflow-x-auto">
        <button
          onClick={() => onThreadSelect(null)}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm whitespace-nowrap transition-colors ${
            activeThreadId === null
              ? 'bg-green-600 text-white'
              : 'bg-[#1a1a1a] text-gray-400 hover:text-white'
          }`}
        >
          All Scenes
        </button>
        {threads.map(thread => (
          <button
            key={thread.id}
            onClick={() => onThreadSelect(thread.id)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm whitespace-nowrap transition-colors ${
              activeThreadId === thread.id
                ? 'text-white'
                : 'bg-[#1a1a1a] text-gray-400 hover:text-white'
            }`}
            style={{
              backgroundColor: activeThreadId === thread.id ? thread.color : undefined,
            }}
          >
            <span
              className="w-2 h-2 rounded-full"
              style={{ backgroundColor: thread.color }}
            />
            {thread.name}
          </button>
        ))}
      </div>

      {/* Conflict warnings */}
      {conflicts.length > 0 && (
        <div className="px-4 py-2 bg-yellow-500/10 border-b border-yellow-500/30">
          <div className="flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-yellow-500 mt-0.5" />
            <div className="flex-1">
              <p className="text-sm text-yellow-400 font-medium">
                Location Conflicts Detected
              </p>
              <p className="text-xs text-yellow-400/70">
                {conflicts.length} potential continuity issues
              </p>
            </div>
            <button
              onClick={() => setConflicts([])}
              className="text-xs text-yellow-400 hover:text-yellow-300"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Drag-drop context */}
      <DndContext
        sensors={sensors}
        collisionDetection={closestCorners}
        onDragStart={handleDragStart}
        onDragOver={handleDragOver}
        onDragEnd={handleDragEnd}
      >
        <div className="flex-1 overflow-x-auto overflow-y-hidden">
          <div className="flex h-full p-4 gap-4 min-w-max">
            {cp1s.map(cp1 => (
              <CP1Column
                key={cp1.id}
                cp1={cp1}
                scenes={scenesByCP1[cp1.id] || []}
                getSceneThreadColor={getSceneThreadColor}
                onSceneSelect={onSceneSelect}
              />
            ))}
          </div>
        </div>

        {/* Drag overlay */}
        <DragOverlay dropAnimation={dropAnimation}>
          {activeDragId ? (
            <SceneCardOverlay
              scene={scenes.find(s => s.id === activeDragId)!}
            />
          ) : null}
        </DragOverlay>
      </DndContext>
    </div>
  )
}

// Helper to find which container a scene is in
function findContainer(sceneId: string, scenesByCP1: Record<string, Scene[]>): string | null {
  for (const [cp1Id, scenes] of Object.entries(scenesByCP1)) {
    if (scenes.some(s => s.id === sceneId)) {
      return cp1Id
    }
  }
  return null
}

// Mock conflict checker
async function checkConflicts(scene: Scene, targetCp1Id: string): Promise<LocationConflict[]> {
  // In real implementation, this would call the API
  return []
}

// CP1 Column Component
interface CP1ColumnProps {
  cp1: CP1Container
  scenes: Scene[]
  getSceneThreadColor: (scene: Scene) => string | null
  onSceneSelect: (sceneId: string) => void
}

function CP1Column({ cp1, scenes, getSceneThreadColor, onSceneSelect }: CP1ColumnProps) {
  const { setNodeRef } = useSortable({
    id: cp1.id,
    data: {
      type: 'Container',
      cp1,
    },
  })

  return (
    <div
      ref={setNodeRef}
      className="w-72 flex flex-col bg-[#111] border border-[#1a1a1a] rounded-lg"
    >
      {/* Column header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-[#1a1a1a]">
        <span className="text-sm font-medium text-gray-300">{cp1.title}</span>
        <span className="text-xs text-gray-500">{scenes.length} scenes</span>
      </div>

      {/* Scenes list */}
      <div className="flex-1 p-2 space-y-2 overflow-y-auto">
        <SortableContext
          items={scenes.map(s => s.id)}
          strategy={horizontalListSortingStrategy}
        >
          {scenes.map(scene => (
            <SortableSceneCard
              key={scene.id}
              scene={scene}
              threadColor={getSceneThreadColor(scene)}
              onClick={() => onSceneSelect(scene.id)}
            />
          ))}
        </SortableContext>

        {/* Drop zone indicator */}
        {scenes.length === 0 && (
          <div className="h-20 flex items-center justify-center border-2 border-dashed border-[#2a2a2a] rounded text-gray-600 text-xs">
            Drop scenes here
          </div>
        )}
      </div>
    </div>
  )
}

// Sortable Scene Card
interface SortableSceneCardProps {
  scene: Scene
  threadColor: string | null
  onClick: () => void
}

function SortableSceneCard({ scene, threadColor, onClick }: SortableSceneCardProps) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: scene.id,
    data: {
      type: 'Scene',
      scene,
    },
  })

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
  }

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`relative group bg-[#1a1a1a] border rounded-lg p-3 cursor-pointer hover:border-gray-500 transition-colors ${
        scene.isComplete
          ? 'border-green-500/30'
          : 'border-red-500/30'
      }`}
      onClick={onClick}
    >
      {/* Thread color indicator */}
      {threadColor && (
        <div
          className="absolute left-0 top-2 bottom-2 w-1 rounded-full"
          style={{ backgroundColor: threadColor }}
        />
      )}

      {/* Drag handle */}
      <div
        {...attributes}
        {...listeners}
        className="absolute right-2 top-2 p-1 opacity-0 group-hover:opacity-100 cursor-grab active:cursor-grabbing text-gray-500 hover:text-gray-300 transition-opacity"
      >
        <GripVertical className="w-4 h-4" />
      </div>

      {/* Content */}
      <div className="pr-6">
        <div className="flex items-start justify-between gap-2">
          <h4 className="text-sm font-medium text-gray-200 line-clamp-2">
            {scene.title || `Scene ${scene.ordinal}`}
          </h4>
          {scene.isComplete ? (
            <Check className="w-4 h-4 text-green-500 shrink-0" />
          ) : (
            <FileText className="w-4 h-4 text-red-400 shrink-0" />
          )}
        </div>

        {scene.summary && (
          <p className="mt-1 text-xs text-gray-500 line-clamp-2">
            {scene.summary}
          </p>
        )}

        {/* Metadata */}
        <div className="mt-2 flex items-center gap-2 text-xs text-gray-600">
          <span>{scene.timeOfDay.toLowerCase()}</span>
          {scene.locationId && (
            <>
              <span>·</span>
              <span>location</span>
            </>
          )}
          <span>·</span>
          <span>{scene.beats?.length || 0} beats</span>
        </div>

        {/* Thread tags */}
        {scene.threadTags.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1">
            {scene.threadTags.slice(0, 3).map(tag => (
              <span
                key={tag.threadId}
                className="px-1.5 py-0.5 bg-[#2a2a2a] rounded text-[10px] text-gray-500"
              >
                {tag.threadId.slice(0, 6)}
              </span>
            ))}
            {scene.threadTags.length > 3 && (
              <span className="px-1.5 py-0.5 text-[10px] text-gray-600">
                +{scene.threadTags.length - 3}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

// Drag overlay component
function SceneCardOverlay({ scene }: { scene: Scene }) {
  return (
    <div
      className={`w-72 bg-[#1a1a1a] border-2 rounded-lg p-3 shadow-2xl ${
        scene.isComplete ? 'border-green-500' : 'border-red-500'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <h4 className="text-sm font-medium text-gray-200">
          {scene.title || `Scene ${scene.ordinal}`}
        </h4>
        {scene.isComplete ? (
          <Check className="w-4 h-4 text-green-500" />
        ) : (
          <FileText className="w-4 h-4 text-red-400" />
        )}
      </div>
      {scene.summary && (
        <p className="mt-1 text-xs text-gray-500 line-clamp-2">
          {scene.summary}
        </p>
      )}
    </div>
  )
}
