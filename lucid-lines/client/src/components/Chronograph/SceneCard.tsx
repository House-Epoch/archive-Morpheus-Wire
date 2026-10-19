/**
 * SCENE CARD — Draggable card representing a GP1 scene.
 *
 * RED border = INCOMPLETE (outline only, no prose yet)
 * GREEN border = COMPLETE (prose exists with beats)
 * Narrative tags (thread badges), summary, temporal metadata, location conflict flag.
 */

import React from 'react';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import {
  GripVertical, MapPin, Clock, AlertTriangle,
  Tag, FileText, Sun, Moon, Sunrise, Sunset, CloudSun,
} from 'lucide-react';

export interface SceneCardData {
  id: string;
  title: string;
  summary: string | null;
  locationName: string | null;
  timeOfDay: string | null;
  explicitTime: string | null;
  hasProse: boolean;
  beatCount: number;
  threadTags: Array<{ id: string; name: string; color: string }>;
  hasLocationConflict: boolean;
  conflictMessage?: string;
  sequence: number;
}

interface SceneCardProps {
  card: SceneCardData;
  isSelected: boolean;
  onSelect: (id: string) => void;
  onDoubleClick: (id: string) => void;
}

const TIME_ICONS: Record<string, React.ReactNode> = {
  dawn: <Sunrise className="w-2.5 h-2.5" />,
  morning: <Sun className="w-2.5 h-2.5" />,
  midday: <Sun className="w-2.5 h-2.5" />,
  afternoon: <CloudSun className="w-2.5 h-2.5" />,
  dusk: <Sunset className="w-2.5 h-2.5" />,
  night: <Moon className="w-2.5 h-2.5" />,
};

export default function SceneCard({ card, isSelected, onSelect, onDoubleClick }: SceneCardProps) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: card.id });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
  };

  const borderColor = card.hasProse ? 'border-green-500/40' : 'border-red-500/40';
  const statusDot = card.hasProse ? 'bg-green-500' : 'bg-red-500';

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`group border rounded-lg bg-slate-900/80 hover:bg-slate-800/80 transition-all cursor-pointer ${borderColor} ${
        isSelected ? 'ring-1 ring-purple-500/50' : ''
      } ${isDragging ? 'shadow-xl' : 'shadow-sm'}`}
      onClick={() => onSelect(card.id)}
      onDoubleClick={() => onDoubleClick(card.id)}
    >
      {/* Drag handle + header */}
      <div className="flex items-center gap-1.5 px-2 py-1.5 border-b border-slate-800/50">
        <button
          className="p-0.5 text-slate-600 hover:text-slate-400 cursor-grab active:cursor-grabbing"
          {...attributes}
          {...listeners}
        >
          <GripVertical className="w-3 h-3" />
        </button>

        <div className={`w-1.5 h-1.5 rounded-full ${statusDot}`} />

        <span className="text-xs font-medium text-slate-300 flex-1 truncate">
          {card.title || `Scene ${card.sequence}`}
        </span>

        {/* Location conflict flag */}
        {card.hasLocationConflict && (
          <span className="text-amber-400" title={card.conflictMessage || 'Location conflict'}>
            <AlertTriangle className="w-3 h-3" />
          </span>
        )}

        {/* Time of day */}
        {card.timeOfDay && (
          <span className="text-slate-500" title={card.timeOfDay}>
            {TIME_ICONS[card.timeOfDay] || <Clock className="w-2.5 h-2.5" />}
          </span>
        )}
      </div>

      {/* Body */}
      <div className="px-2 py-1.5">
        {/* Location */}
        {card.locationName && (
          <div className="flex items-center gap-1 text-[10px] text-slate-500 mb-1">
            <MapPin className="w-2.5 h-2.5" />
            <span className="truncate">{card.locationName}</span>
            {card.explicitTime && (
              <span className="ml-auto text-slate-600">{card.explicitTime}</span>
            )}
          </div>
        )}

        {/* Summary */}
        {card.summary && (
          <p className="text-[11px] text-slate-400 leading-snug line-clamp-3 mb-1.5">
            {card.summary}
          </p>
        )}

        {/* Thread tags */}
        {card.threadTags.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-1">
            {card.threadTags.map(tag => (
              <span
                key={tag.id}
                className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-medium"
                style={{
                  backgroundColor: `${tag.color}15`,
                  color: tag.color,
                  border: `1px solid ${tag.color}30`,
                }}
              >
                <Tag className="w-2 h-2" />
                {tag.name}
              </span>
            ))}
          </div>
        )}

        {/* Footer stats */}
        <div className="flex items-center gap-2 text-[10px] text-slate-600">
          <span className="flex items-center gap-0.5">
            <FileText className="w-2.5 h-2.5" />
            {card.beatCount} beats
          </span>
          <span>{card.hasProse ? 'Written' : 'Outline only'}</span>
        </div>
      </div>
    </div>
  );
}
