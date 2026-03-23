/**
 * ENTITY PROFILE — Page 3: State
 * Beat-anchored state timeline with highlightable point ranges.
 * Outfit/mood/injury modifiers anchored to trigger_beat + resolution_beat.
 *
 * When resolution_beat is deleted → yellow indicator: "Resolution removed — still active?"
 * States are ANCHORED TO BEAT IDs, NOT sequence integers (resilient to reordering).
 */

import React, { useState } from 'react';
import {
  Shirt, Smile, Heart, Zap, AlertTriangle,
  Plus, X, ChevronRight, ArrowRight,
} from 'lucide-react';

interface CharacterState {
  id: string;
  stateType: string;
  stateValue: string;
  triggerBeatId: string;
  triggerBeatLabel?: string;
  resolutionBeatId: string | null;
  resolutionBeatLabel?: string | null;
  isActive: boolean; // computed: resolutionBeatId === null
  isOrphaned: boolean; // resolution was deleted (SET NULL cascade)
}

interface StatePageProps {
  entityId: string;
  entityName: string;
  states: CharacterState[];
  onAddState: (stateType: string, stateValue: string, triggerBeatId: string) => Promise<void>;
  onUpdateState: (stateId: string, updates: Partial<{ resolutionBeatId: string | null; stateValue: string }>) => Promise<void>;
  onDeleteState: (stateId: string) => Promise<void>;
  availableBeats: Array<{ id: string; label: string }>;
}

const STATE_TYPE_ICONS: Record<string, React.ReactNode> = {
  mood: <Smile className="w-3.5 h-3.5" />,
  outfit: <Shirt className="w-3.5 h-3.5" />,
  injury: <Heart className="w-3.5 h-3.5" />,
  status: <Zap className="w-3.5 h-3.5" />,
  power_level: <Zap className="w-3.5 h-3.5" />,
  transformation: <Zap className="w-3.5 h-3.5" />,
};

const STATE_TYPE_COLORS: Record<string, string> = {
  mood: 'bg-blue-500/10 border-blue-500/30 text-blue-400',
  outfit: 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400',
  injury: 'bg-red-500/10 border-red-500/30 text-red-400',
  status: 'bg-amber-500/10 border-amber-500/30 text-amber-400',
  power_level: 'bg-purple-500/10 border-purple-500/30 text-purple-400',
  transformation: 'bg-cyan-500/10 border-cyan-500/30 text-cyan-400',
};

export default function StatePage({
  entityId,
  entityName,
  states,
  onAddState,
  onUpdateState,
  onDeleteState,
  availableBeats,
}: StatePageProps) {
  const [showAdd, setShowAdd] = useState(false);
  const [newType, setNewType] = useState('mood');
  const [newValue, setNewValue] = useState('');
  const [newTrigger, setNewTrigger] = useState('');

  const activeStates = states.filter(s => s.isActive);
  const resolvedStates = states.filter(s => !s.isActive);

  const handleAdd = async () => {
    if (!newValue.trim() || !newTrigger) return;
    await onAddState(newType, newValue.trim(), newTrigger);
    setNewValue('');
    setNewTrigger('');
    setShowAdd(false);
  };

  return (
    <div className="p-4 space-y-6">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-slate-200">{entityName}'s States</h3>
        <button
          onClick={() => setShowAdd(!showAdd)}
          className="flex items-center gap-1 px-2 py-1 text-xs text-purple-400 hover:bg-purple-500/10 rounded transition-colors"
        >
          <Plus className="w-3 h-3" /> Add State
        </button>
      </div>

      {/* Add form */}
      {showAdd && (
        <div className="border border-slate-700 rounded-lg p-3 bg-slate-800/30 space-y-2">
          <div className="flex gap-2">
            <select
              value={newType}
              onChange={e => setNewType(e.target.value)}
              className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none"
            >
              <option value="mood">Mood</option>
              <option value="outfit">Outfit</option>
              <option value="injury">Injury</option>
              <option value="status">Status</option>
              <option value="power_level">Power Level</option>
              <option value="transformation">Transformation</option>
            </select>
            <input
              value={newValue}
              onChange={e => setNewValue(e.target.value)}
              placeholder="Description (e.g., 'wearing torn cloak')"
              className="flex-1 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none focus:border-purple-500/50"
            />
          </div>
          <div className="flex gap-2 items-center">
            <span className="text-xs text-slate-500">Trigger beat:</span>
            <select
              value={newTrigger}
              onChange={e => setNewTrigger(e.target.value)}
              className="flex-1 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none"
            >
              <option value="">Select beat...</option>
              {availableBeats.map(b => (
                <option key={b.id} value={b.id}>{b.label}</option>
              ))}
            </select>
            <button onClick={handleAdd} className="px-2 py-1 bg-purple-500/20 text-purple-400 rounded text-xs hover:bg-purple-500/30">Create</button>
            <button onClick={() => setShowAdd(false)} className="p-1 text-slate-500"><X className="w-3 h-3" /></button>
          </div>
        </div>
      )}

      {/* Active States */}
      {activeStates.length > 0 && (
        <div>
          <h4 className="text-xs text-slate-500 font-medium uppercase tracking-wider mb-2">Active</h4>
          <div className="space-y-1.5">
            {activeStates.map(state => (
              <StateRow
                key={state.id}
                state={state}
                availableBeats={availableBeats}
                onUpdate={onUpdateState}
                onDelete={onDeleteState}
              />
            ))}
          </div>
        </div>
      )}

      {/* Resolved States */}
      {resolvedStates.length > 0 && (
        <div>
          <h4 className="text-xs text-slate-500 font-medium uppercase tracking-wider mb-2">Resolved</h4>
          <div className="space-y-1.5">
            {resolvedStates.map(state => (
              <StateRow
                key={state.id}
                state={state}
                availableBeats={availableBeats}
                onUpdate={onUpdateState}
                onDelete={onDeleteState}
              />
            ))}
          </div>
        </div>
      )}

      {states.length === 0 && !showAdd && (
        <div className="text-center py-12 text-slate-600 text-sm">
          No states defined. Add outfit changes, mood shifts, injuries, or transformations.
        </div>
      )}
    </div>
  );
}

function StateRow({
  state,
  availableBeats,
  onUpdate,
  onDelete,
}: {
  state: CharacterState;
  availableBeats: Array<{ id: string; label: string }>;
  onUpdate: (stateId: string, updates: any) => Promise<void>;
  onDelete: (stateId: string) => Promise<void>;
}) {
  const colors = STATE_TYPE_COLORS[state.stateType] || 'bg-slate-800 border-slate-700 text-slate-400';

  return (
    <div className={`group flex items-center gap-2 px-3 py-2 border rounded-lg ${colors} transition-colors`}>
      <div className="flex-shrink-0">
        {STATE_TYPE_ICONS[state.stateType] || <Zap className="w-3.5 h-3.5" />}
      </div>

      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-medium">{state.stateValue}</span>
          <span className="text-[9px] text-slate-600 uppercase">{state.stateType}</span>
        </div>
        <div className="flex items-center gap-1 text-[10px] text-slate-500 mt-0.5">
          <span>{state.triggerBeatLabel || state.triggerBeatId.slice(0, 12)}</span>
          <ArrowRight className="w-2.5 h-2.5" />
          {state.isActive ? (
            <span className="text-amber-400/70 font-medium">Ongoing</span>
          ) : state.isOrphaned ? (
            <span className="text-yellow-400/70 flex items-center gap-0.5">
              <AlertTriangle className="w-2.5 h-2.5" /> Resolution removed — still active?
            </span>
          ) : (
            <span>{state.resolutionBeatLabel || state.resolutionBeatId?.slice(0, 12)}</span>
          )}
        </div>
      </div>

      <div className="flex gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
        {state.isActive && (
          <select
            onChange={e => { if (e.target.value) onUpdate(state.id, { resolutionBeatId: e.target.value }); }}
            className="bg-slate-800 border border-slate-700 rounded px-1 py-0.5 text-[10px] text-slate-300"
            defaultValue=""
          >
            <option value="">Resolve at...</option>
            {availableBeats.map(b => (
              <option key={b.id} value={b.id}>{b.label}</option>
            ))}
          </select>
        )}
        <button onClick={() => onDelete(state.id)} className="p-0.5 text-slate-600 hover:text-red-400">
          <X className="w-3 h-3" />
        </button>
      </div>
    </div>
  );
}
