/**
 * SUB-ENTRY MANAGER — Entity Container Model UI
 *
 * Add/edit/remove individual sub-entries grouped by category.
 * Each fact is a discrete, individually manageable entry.
 */

import React, { useState } from 'react';
import { Plus, Pencil, Trash2, Check, X, GripVertical } from 'lucide-react';

interface SubEntry {
  id: string;
  category: string;
  fieldName: string;
  fieldValue: string | null;
  origin: string;
  confidence: number | null;
  ordinal: number | null;
}

interface SubEntryManagerProps {
  entityId: string;
  entityType: string;
  subEntries: Record<string, SubEntry[]>;
  onAdd: (category: string, fieldName: string, fieldValue: string) => Promise<void>;
  onEdit: (subId: string, fieldValue: string) => Promise<void>;
  onDelete: (subId: string) => Promise<void>;
}

const CATEGORY_LABELS: Record<string, string> = {
  identity: 'Identity',
  appearance: 'Appearance',
  personality: 'Personality & Behavior',
  voice: 'Voice & Speech',
  narrative: 'Narrative',
  goals: 'Goals & Motivation',
  backstory: 'Backstory',
  occupation: 'Occupation',
  core: 'Core',
  description: 'Description',
  connections: 'Connections',
  temporal: 'Temporal',
  features: 'Features',
  access: 'Access',
  ownership: 'Ownership',
  properties: 'Properties',
  function: 'Function',
  technology: 'Technology',
  society: 'Society',
  geography: 'Geography',
  conflict: 'Conflict',
  tone: 'Tone',
  visual: 'Visual Style',
  structure: 'Structure',
  members: 'Members',
  territory: 'Territory',
  theme: 'Theme',
};

const CATEGORY_ORDER: Record<string, string[]> = {
  character: ['identity', 'appearance', 'personality', 'voice', 'narrative', 'goals', 'backstory', 'occupation'],
  location: ['core', 'description', 'features', 'connections', 'temporal', 'access'],
  prop: ['core', 'description', 'ownership', 'properties', 'function'],
  world: ['core', 'technology', 'society', 'geography', 'conflict', 'tone', 'visual'],
  world_detail: ['core', 'structure', 'goals', 'members', 'territory', 'theme'],
};

export default function SubEntryManager({
  entityId,
  entityType,
  subEntries,
  onAdd,
  onEdit,
  onDelete,
}: SubEntryManagerProps) {
  const categories = CATEGORY_ORDER[entityType] || Object.keys(subEntries);
  const allCategories = new Set([...categories, ...Object.keys(subEntries)]);

  return (
    <div className="space-y-4">
      {[...allCategories].map(category => {
        const entries = subEntries[category] || [];
        return (
          <CategorySection
            key={category}
            category={category}
            label={CATEGORY_LABELS[category] || category}
            entries={entries}
            onAdd={(fieldName, fieldValue) => onAdd(category, fieldName, fieldValue)}
            onEdit={onEdit}
            onDelete={onDelete}
          />
        );
      })}
    </div>
  );
}

function CategorySection({
  category,
  label,
  entries,
  onAdd,
  onEdit,
  onDelete,
}: {
  category: string;
  label: string;
  entries: SubEntry[];
  onAdd: (fieldName: string, fieldValue: string) => Promise<void>;
  onEdit: (subId: string, fieldValue: string) => Promise<void>;
  onDelete: (subId: string) => Promise<void>;
}) {
  const [isAdding, setIsAdding] = useState(false);
  const [newField, setNewField] = useState('');
  const [newValue, setNewValue] = useState('');

  const handleAdd = async () => {
    if (!newField.trim() || !newValue.trim()) return;
    await onAdd(newField.trim(), newValue.trim());
    setNewField('');
    setNewValue('');
    setIsAdding(false);
  };

  return (
    <div className="border border-slate-800 rounded-lg overflow-hidden">
      <div className="flex items-center justify-between px-3 py-2 bg-slate-800/30">
        <h4 className="text-xs font-medium text-slate-400 uppercase tracking-wider">{label}</h4>
        <button
          onClick={() => setIsAdding(true)}
          className="p-1 rounded text-slate-500 hover:text-purple-400 hover:bg-purple-500/10 transition-colors"
          title="Add entry"
        >
          <Plus className="w-3 h-3" />
        </button>
      </div>

      <div className="divide-y divide-slate-800/50">
        {entries.map(entry => (
          <EntryRow key={entry.id} entry={entry} onEdit={onEdit} onDelete={onDelete} />
        ))}

        {entries.length === 0 && !isAdding && (
          <div className="px-3 py-2 text-xs text-slate-600 italic">No entries yet</div>
        )}

        {isAdding && (
          <div className="px-3 py-2 flex gap-2 items-start bg-slate-800/10">
            <input
              value={newField}
              onChange={e => setNewField(e.target.value)}
              placeholder="Field name"
              className="flex-shrink-0 w-28 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none focus:border-purple-500/50"
              autoFocus
            />
            <input
              value={newValue}
              onChange={e => setNewValue(e.target.value)}
              placeholder="Value"
              className="flex-1 bg-slate-800 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none focus:border-purple-500/50"
              onKeyDown={e => e.key === 'Enter' && handleAdd()}
            />
            <button onClick={handleAdd} className="p-1 text-green-400 hover:bg-green-500/10 rounded"><Check className="w-3 h-3" /></button>
            <button onClick={() => setIsAdding(false)} className="p-1 text-slate-500 hover:bg-slate-700 rounded"><X className="w-3 h-3" /></button>
          </div>
        )}
      </div>
    </div>
  );
}

function EntryRow({
  entry,
  onEdit,
  onDelete,
}: {
  entry: SubEntry;
  onEdit: (subId: string, fieldValue: string) => Promise<void>;
  onDelete: (subId: string) => Promise<void>;
}) {
  const [isEditing, setIsEditing] = useState(false);
  const [editValue, setEditValue] = useState(entry.fieldValue || '');

  const handleSave = async () => {
    await onEdit(entry.id, editValue);
    setIsEditing(false);
  };

  return (
    <div className="group flex items-start gap-2 px-3 py-1.5 hover:bg-slate-800/20 transition-colors">
      <span className="text-xs text-slate-500 w-28 flex-shrink-0 pt-0.5 font-mono">
        {entry.fieldName}
      </span>

      {isEditing ? (
        <div className="flex-1 flex gap-1">
          <input
            value={editValue}
            onChange={e => setEditValue(e.target.value)}
            className="flex-1 bg-slate-800 border border-slate-700 rounded px-2 py-0.5 text-xs text-slate-200 outline-none focus:border-purple-500/50"
            autoFocus
            onKeyDown={e => { if (e.key === 'Enter') handleSave(); if (e.key === 'Escape') setIsEditing(false); }}
          />
          <button onClick={handleSave} className="p-0.5 text-green-400"><Check className="w-3 h-3" /></button>
          <button onClick={() => setIsEditing(false)} className="p-0.5 text-slate-500"><X className="w-3 h-3" /></button>
        </div>
      ) : (
        <>
          <span className="flex-1 text-xs text-slate-300 leading-relaxed">{entry.fieldValue || '—'}</span>
          {entry.origin !== 'user' && (
            <span className="text-[9px] text-slate-600 px-1 py-0.5 bg-slate-800 rounded">{entry.origin}</span>
          )}
          <div className="flex gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
            <button onClick={() => { setEditValue(entry.fieldValue || ''); setIsEditing(true); }} className="p-0.5 text-slate-500 hover:text-blue-400"><Pencil className="w-2.5 h-2.5" /></button>
            <button onClick={() => onDelete(entry.id)} className="p-0.5 text-slate-500 hover:text-red-400"><Trash2 className="w-2.5 h-2.5" /></button>
          </div>
        </>
      )}
    </div>
  );
}
