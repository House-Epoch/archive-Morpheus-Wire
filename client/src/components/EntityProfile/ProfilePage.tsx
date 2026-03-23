/**
 * ENTITY PROFILE — Page 1: Profile
 * Sub-entry containers for all entity data.
 * Character: appearance, behavior, vocal, dynamics, relationships.
 */

import React, { useState, useEffect } from 'react';
import { User, MapPin, Package, Globe, Settings, Tag, Plus, X } from 'lucide-react';
import SubEntryManager from './SubEntryManager';

interface ProfilePageProps {
  entityId: string;
  entityType: string;
  entityData: any;
  onAddSubEntry: (category: string, fieldName: string, fieldValue: string) => Promise<void>;
  onEditSubEntry: (subId: string, fieldValue: string) => Promise<void>;
  onDeleteSubEntry: (subId: string) => Promise<void>;
  onAddAlias: (aliasName: string, aliasType: string) => Promise<void>;
  onDeleteAlias: (aliasId: string) => Promise<void>;
}

const TYPE_ICONS: Record<string, React.ReactNode> = {
  character: <User className="w-4 h-4" />,
  location: <MapPin className="w-4 h-4" />,
  prop: <Package className="w-4 h-4" />,
  world: <Globe className="w-4 h-4" />,
  world_detail: <Settings className="w-4 h-4" />,
};

export default function ProfilePage({
  entityId,
  entityType,
  entityData,
  onAddSubEntry,
  onEditSubEntry,
  onDeleteSubEntry,
  onAddAlias,
  onDeleteAlias,
}: ProfilePageProps) {
  const [newAlias, setNewAlias] = useState('');

  return (
    <div className="space-y-6 p-4">
      {/* Header */}
      <div className="flex items-center gap-3">
        <div className="p-2 bg-slate-800 rounded-lg text-purple-400">
          {TYPE_ICONS[entityType] || <Settings className="w-4 h-4" />}
        </div>
        <div>
          <h2 className="text-lg font-semibold text-slate-100">{entityData.name}</h2>
          <p className="text-xs text-slate-500 capitalize">{entityType.replace('_', ' ')}</p>
        </div>
        {entityData.mentionCount > 0 && (
          <span className="ml-auto text-xs text-slate-600">{entityData.mentionCount} mentions</span>
        )}
      </div>

      {/* Aliases */}
      <div className="border border-slate-800 rounded-lg p-3">
        <h4 className="text-xs font-medium text-slate-400 uppercase tracking-wider mb-2">Aliases</h4>
        <div className="flex flex-wrap gap-1.5 mb-2">
          {(entityData.aliases || []).map((alias: any) => (
            <span
              key={alias.id}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs ${
                alias.isPrimary
                  ? 'bg-purple-500/15 text-purple-300 border border-purple-500/30'
                  : 'bg-slate-800 text-slate-400 border border-slate-700'
              }`}
            >
              {alias.aliasName}
              <span className="text-[9px] text-slate-600">{alias.aliasType}</span>
              <button onClick={() => onDeleteAlias(alias.id)} className="ml-0.5 text-slate-600 hover:text-red-400">
                <X className="w-2.5 h-2.5" />
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-1.5">
          <input
            value={newAlias}
            onChange={e => setNewAlias(e.target.value)}
            placeholder="Add alias..."
            className="flex-1 bg-slate-800/50 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none focus:border-purple-500/50"
            onKeyDown={e => {
              if (e.key === 'Enter' && newAlias.trim()) {
                onAddAlias(newAlias.trim(), 'nickname');
                setNewAlias('');
              }
            }}
          />
          <button
            onClick={() => { if (newAlias.trim()) { onAddAlias(newAlias.trim(), 'nickname'); setNewAlias(''); } }}
            className="p-1 text-slate-500 hover:text-purple-400"
          >
            <Plus className="w-3 h-3" />
          </button>
        </div>
      </div>

      {/* User Tags */}
      {entityData.userTags?.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {entityData.userTags.map((tag: string, i: number) => (
            <span key={i} className="inline-flex items-center gap-1 px-2 py-0.5 bg-slate-800 text-slate-400 rounded text-[10px]">
              <Tag className="w-2.5 h-2.5" /> {tag}
            </span>
          ))}
        </div>
      )}

      {/* Sub-Entries */}
      <SubEntryManager
        entityId={entityId}
        entityType={entityType}
        subEntries={entityData.subEntries || {}}
        onAdd={onAddSubEntry}
        onEdit={onEditSubEntry}
        onDelete={onDeleteSubEntry}
      />
    </div>
  );
}
