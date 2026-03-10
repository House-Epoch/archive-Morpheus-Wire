/**
 * Scripts View — CLR-015/019
 * Writer IS Script. Displays point hierarchy at each zoom level.
 * Series zoom: grid of Season cards
 * Season zoom: grid of Episode cards
 * Episode zoom: full beat-level prose with Scene headings
 */
import { useEffect, useState } from 'react';
import { useProjectStore } from '../../stores/project-store';
import { useScopeStore } from '../../stores/scope-store';
import { api } from '../../ipc/renderer-api';
import { PointCard } from './PointCard';
import { GrainEditor } from './GrainEditor';
import { Breadcrumb } from '../shared/Breadcrumb';
import { Card } from '../shared/Card';

import type { PointRow } from '../../types/electron';

// Grain-level tiers: always show editor, not card grid
const GRAIN_TIERS = new Set(['beat', 'panel']);

export function ScriptsView() {
  const { metadata } = useProjectStore();
  const { focusedPointId, breadcrumb, drillDown, drillUp, resetScope } = useScopeStore();
  const [children, setChildren] = useState<PointRow[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!metadata) return;
    setLoading(true);
    const fetchChildren = async () => {
      try {
        const result = await api.point.children(focusedPointId);
        setChildren(result);
      } catch {
        setChildren([]);
      }
      setLoading(false);
    };
    fetchChildren();
  }, [metadata, focusedPointId]);

  const handleDrillDown = (point: PointRow) => {
    drillDown({ id: point.id, title: point.title, tier: point.tier });
  };

  const handleAddSegment = async () => {
    const childTier = children.length > 0
      ? children[0].tier
      : (breadcrumb.length > 0 ? 'beat' : 'season');

    try {
      await api.point.create(focusedPointId, childTier, `New ${childTier}`);
      // Refresh
      const result = await api.point.children(focusedPointId);
      setChildren(result);
    } catch { /* handled */ }
  };

  const handleSaveGrain = async (pointId: string, fields: Record<string, string | null>) => {
    try {
      await api.point.update(pointId, fields);
    } catch { /* handled */ }
  };

  // Build breadcrumb items
  const breadcrumbItems = [
    { label: metadata?.name ?? 'Project', onClick: resetScope },
    ...breadcrumb.map((b, i) => ({
      label: b.title,
      onClick: () => {
        // Drill to this level
        const newBreadcrumb = breadcrumb.slice(0, i + 1);
        useScopeStore.getState().setFocusedPoint(b.id, newBreadcrumb);
      },
    })),
  ];

  // Are we at grain level?
  const isGrain = children.length > 0 && GRAIN_TIERS.has(children[0].tier);

  return (
    <div>
      {/* Breadcrumb */}
      {breadcrumb.length > 0 && (
        <div className="flex items-center gap-2 mb-4 text-xs text-text-muted">
          {breadcrumbItems.map((item, i) => (
            <span key={i} className="flex items-center gap-1">
              {i > 0 && <span className="mx-1">&gt;</span>}
              <button
                onClick={item.onClick}
                className="hover:text-accent transition-colors"
              >
                {item.label}
              </button>
            </span>
          ))}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-text-muted py-8 text-center">Loading...</p>
      ) : children.length === 0 ? (
        <div className="text-center py-12">
          <p className="text-sm text-text-muted mb-4">
            {focusedPointId
              ? 'No child points yet. Add a segment to start writing.'
              : 'No structure yet. Create your first segment or run the ingestion pipeline.'}
          </p>
          <button
            onClick={handleAddSegment}
            className="px-4 py-2 bg-accent text-white rounded-lg text-sm hover:bg-accent/90 transition-colors"
          >
            + Add Segment
          </button>
        </div>
      ) : isGrain ? (
        /* Grain-level: show editors */
        <div className="space-y-4">
          {children.map((point) => (
            <div key={point.id}>
              <h3 className="text-sm font-semibold text-text-primary mb-2">{point.title}</h3>
              <GrainEditor
                pointId={point.id}
                dialogue={point.content_dialogue}
                visual={point.content_visual}
                action={point.content_action}
                state={point.content_state}
                signaled={point.signaled === 1}
                onSave={(fields) => handleSaveGrain(point.id, fields)}
              />
            </div>
          ))}
          <Card className="border-dashed flex items-center justify-center min-h-[60px]">
            <button
              onClick={handleAddSegment}
              className="text-accent hover:text-accent-hover text-sm font-medium"
            >
              + Add {children[0]?.tier ?? 'Beat'}
            </button>
          </Card>
        </div>
      ) : (
        /* Card grid for higher tiers */
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {children.map((point) => (
            <PointCard
              key={point.id}
              id={point.id}
              title={point.title}
              tier={point.tier}
              summary={point.content_dialogue}
              signaled={point.signaled === 1}
              narrativeThread={point.narrative_thread_id}
              onClick={() => handleDrillDown(point)}
            />
          ))}
          <Card className="border-dashed flex items-center justify-center min-h-[120px]">
            <button
              onClick={handleAddSegment}
              className="text-accent hover:text-accent-hover text-sm font-medium"
            >
              + Add {children[0]?.tier ?? 'Segment'}
            </button>
          </Card>
        </div>
      )}
    </div>
  );
}
