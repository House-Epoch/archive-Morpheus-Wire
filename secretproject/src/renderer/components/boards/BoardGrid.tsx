/**
 * BoardGrid — visual storyboard grid of panels/beats (CLR-016).
 */
import { useState, useEffect } from 'react';
import { api } from '../../ipc/renderer-api';
import { useScopeStore } from '../../stores/scope-store';
import { cn } from '../../lib/utils';
import { PanelCard } from './PanelCard';
import type { PointRow } from '../../types/electron';

export function BoardGrid() {
  const { focusedPointId, drillDown, drillUp, breadcrumb } = useScopeStore();
  const [points, setPoints] = useState<PointRow[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api.point.children(focusedPointId).then((children) => {
      if (!cancelled && children) {
        setPoints(children);
        setSelectedId(null);
      }
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [focusedPointId]);

  const selectedPoint = points.find((p) => p.id === selectedId) ?? null;

  const handleCardClick = (point: PointRow) => {
    if (selectedId === point.id) {
      // Double-click to drill in
      drillDown({ id: point.id, title: point.title, tier: point.tier });
    } else {
      setSelectedId(point.id);
    }
  };

  const handleSaveField = async (
    pointId: string,
    field: string,
    value: string,
  ) => {
    try {
      await api.point.update(pointId, { [field]: value || null });
      setPoints((prev) =>
        prev.map((p) => (p.id === pointId ? { ...p, [field]: value || null } : p)),
      );
    } catch { /* save failed */ }
  };

  return (
    <div className="space-y-4">
      {/* Breadcrumb + controls */}
      <div className="flex items-center gap-2">
        {breadcrumb.length > 0 && (
          <button
            onClick={drillUp}
            className="px-2 py-1 text-xs text-text-muted border border-border rounded hover:text-text-secondary transition-colors"
          >
            &larr; Up
          </button>
        )}
        <div className="text-xs text-text-muted">
          {breadcrumb.length > 0
            ? breadcrumb.map((b) => b.title).join(' > ')
            : 'Project Root'}
        </div>
        <span className="text-[10px] text-text-muted ml-auto">{points.length} items</span>
      </div>

      {/* Loading */}
      {loading && (
        <div className="text-center py-12">
          <div className="inline-block w-5 h-5 border-2 border-accent/30 border-t-accent rounded-full animate-spin" />
        </div>
      )}

      {/* Empty state */}
      {!loading && points.length === 0 && (
        <div className="text-center py-12">
          <p className="text-sm text-text-muted">No points at this level.</p>
          <p className="text-xs text-text-muted mt-1">Create beats in the Scripts view to see them here.</p>
        </div>
      )}

      {/* Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-3">
        {points.map((p) => (
          <PanelCard
            key={p.id}
            point={p}
            selected={selectedId === p.id}
            onClick={() => handleCardClick(p)}
          />
        ))}
      </div>

      {/* Detail panel */}
      {selectedPoint && (
        <div className="border border-border rounded-lg p-4 bg-bg-secondary space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-text-primary">{selectedPoint.title}</p>
              <p className="text-[10px] text-text-muted capitalize">{selectedPoint.tier} &middot; idx {selectedPoint.idx}</p>
            </div>
            <button
              onClick={() => setSelectedId(null)}
              className="text-text-muted hover:text-text-secondary text-sm"
            >
              &times;
            </button>
          </div>

          {/* Editable fields */}
          {(['content_visual', 'content_dialogue', 'content_action', 'content_state'] as const).map((field) => {
            const label = field.replace('content_', '');
            return (
              <div key={field}>
                <label className="text-[10px] text-text-muted uppercase mb-1 block">{label}</label>
                <textarea
                  defaultValue={selectedPoint[field] ?? ''}
                  onBlur={(e) => handleSaveField(selectedPoint.id, field, e.target.value)}
                  placeholder={`Enter ${label}...`}
                  className="w-full bg-bg-primary border border-border rounded-lg p-2 text-xs text-text-secondary resize-none min-h-[60px] focus:border-accent focus:outline-none"
                />
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
