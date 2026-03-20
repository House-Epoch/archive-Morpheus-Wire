'use client';

import { useState, useEffect, useCallback } from 'react';
import { useLucidboard, beatShotRequest, cn } from '../../lib/lucidboard-store';
import type { TimelineCard } from '../../lib/lucidboard-types';
import { Hammer, ImageIcon, AlertCircle, Sparkles, Loader2, RefreshCw, ArrowLeft } from 'lucide-react';

interface ReferenceImagesPanelProps {
  card: TimelineCard;
  projectId: string;
  sourceId?: string;
}

interface EntityPortrait {
  entityId: string;
  entityName: string;
  entityType: 'character' | 'prop' | 'location';
  portraitUrl: string | null;
}

/**
 * ReferenceImagesPanel — Build mode detail panel content
 * 
 * Shows:
 * - Draft image (primary reference for nano-banana-2)
 * - Entity portrait images (for consistency)
 * - Generate Build CTA
 * 
 * This replaces the ContinuityTable when in Build mode.
 */
export function ReferenceImagesPanel({ card, projectId, sourceId }: ReferenceImagesPanelProps) {
  const [portraits, setPortraits] = useState<EntityPortrait[]>([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  
  const { 
    setCardGenStatus, 
    updateCardImageUrl, 
    lucidboardCards,
    setBoardMode,
  } = useLucidboard();

  // Find draft image for this beat (prefer draft-generated, fallback to any)
  const draftCard = lucidboardCards.find(
    c => c.pointId === card.pointId && 
         c.imageUrl && 
         c.id !== card.id &&
         c.id.startsWith('draft-') || c.generationMode === 'draft'
  );
  const draftImage = draftCard?.imageUrl || card.imageUrl;
  const hasDraft = !!draftImage;

  // Fetch entity portraits
  useEffect(() => {
    if (!projectId) return;
    
    const fetchPortraits = async () => {
      setLoading(true);
      setError(null);
      
      try {
        const entityNames = [
          ...(card.characters || []),
          ...(card.props || []),
        ];
        
        const results: EntityPortrait[] = [];
        for (const entityName of entityNames) {
          try {
            // Try to fetch entity portrait from the backend
            const data = await beatShotRequest<{ 
              portraitUrl: string | null; 
              entityType: string;
              entityId: string;
            }>(
              `/projects/${projectId}/entities/${encodeURIComponent(entityName)}/portrait`,
              { method: 'GET' }
            );
            
            results.push({
              entityId: data.entityId || entityName,
              entityName,
              entityType: card.characters?.includes(entityName) ? 'character' : 'prop',
              portraitUrl: data.portraitUrl,
            });
          } catch {
            // Portrait not found or error — add as missing
            results.push({
              entityId: entityName,
              entityName,
              entityType: card.characters?.includes(entityName) ? 'character' : 'prop',
              portraitUrl: null,
            });
          }
        }
        
        setPortraits(results);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load portraits');
      } finally {
        setLoading(false);
      }
    };

    fetchPortraits();
  }, [card, projectId]);

  const handleGenerateBuild = useCallback(async () => {
    if (!sourceId || !hasDraft) return;
    
    setGenerating(true);
    setError(null);
    setCardGenStatus(card.id, { state: 'generating' });

    try {
      const result = await beatShotRequest<{
        generated: number;
        total: number;
        results: Array<{ pointId: string; beatShotId?: string; imageUrl: string; prompt: string; status: string }>;
        errors?: string[];
      }>(`/sources/${sourceId}/generate-frames`, {
        method: 'POST',
        body: JSON.stringify({
          pointIds: [card.pointId],
          mode: 'build',
          // Include reference data
          referenceImages: {
            draft: draftImage,
            entities: portraits
              .filter(p => p.portraitUrl)
              .map(p => ({ id: p.entityId, url: p.portraitUrl })),
          },
        }),
      });

      const frameResult = result.results?.[0];
      if (frameResult?.status === 'complete' && frameResult.imageUrl) {
        // Preload image
        await new Promise<void>((resolve) => {
          const img = new window.Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = frameResult.imageUrl;
        });

        updateCardImageUrl(card.id, frameResult.imageUrl, frameResult.beatShotId);
        setCardGenStatus(frameResult.beatShotId ?? card.id, {
          state: 'complete',
        });
      } else {
        const errorMsg = result.errors?.[0] ?? 'Build generation failed';
        setError(errorMsg);
        setCardGenStatus(card.id, {
          state: 'error',
          error: errorMsg,
        });
      }
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : 'Build generation failed';
      setError(errorMsg);
      setCardGenStatus(card.id, {
        state: 'error',
        error: errorMsg,
      });
    } finally {
      setGenerating(false);
    }
  }, [sourceId, hasDraft, card.id, card.pointId, draftImage, portraits, setCardGenStatus, updateCardImageUrl]);

  const handleSwitchToDraft = useCallback(() => {
    setBoardMode('draft');
  }, [setBoardMode]);

  const missingPortraitCount = portraits.filter(p => !p.portraitUrl).length;
  const hasAllPortraits = missingPortraitCount === 0 && portraits.length > 0;

  return (
    <div className="h-full flex flex-col p-4 space-y-4 overflow-y-auto">
      {/* Header */}
      <div className="flex items-center gap-2">
        <div className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
          <Hammer className="h-4 w-4 text-primary" />
        </div>
        <div>
          <h3 className="text-sm font-semibold text-zinc-200">Build Mode</h3>
          <p className="text-[10px] text-zinc-500">nano-banana-2 • Final quality</p>
        </div>
      </div>

      {/* Beat metadata */}
      <div className="flex flex-wrap gap-1.5">
        {card.location && (
          <span className="px-2 py-1 rounded bg-teal-500/10 border border-teal-500/20 text-[10px] font-medium text-teal-300">{card.location}</span>
        )}
        {card.characters.map((ch, i) => (
          <span key={`ch-${i}`} className="px-2 py-1 rounded bg-orange-500/10 border border-orange-500/20 text-[10px] font-medium text-orange-300">{ch}</span>
        ))}
        {card.props?.map((p, i) => (
          <span key={`pr-${i}`} className="px-2 py-1 rounded bg-purple-500/10 border border-purple-500/20 text-[10px] font-medium text-purple-300">{p}</span>
        ))}
      </div>

      {/* Draft Image Reference */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wider">
            Primary Reference
          </span>
          {hasDraft && (
            <span className="text-[9px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-400 border border-amber-500/30">
              image_input
            </span>
          )}
        </div>
        
        {hasDraft ? (
          <div className="relative rounded-lg overflow-hidden border-2 border-amber-400/50 bg-zinc-900">
            <img 
              src={draftImage} 
              alt="Draft reference" 
              className="w-full aspect-video object-cover"
            />
            <div className="absolute bottom-0 left-0 right-0 px-3 py-2 bg-gradient-to-t from-black/80 to-transparent">
              <p className="text-[11px] text-zinc-200 font-medium">Draft image</p>
              <p className="text-[10px] text-zinc-400">Used as primary reference</p>
            </div>
          </div>
        ) : (
          <div className="aspect-video rounded-lg border-2 border-dashed border-zinc-700 flex flex-col items-center justify-center space-y-2 bg-zinc-900/50">
            <ImageIcon className="h-10 w-10 text-zinc-600" />
            <div className="text-center">
              <p className="text-[11px] text-zinc-500">No draft image available</p>
              <p className="text-[10px] text-zinc-600 mt-0.5">
                Generate in Draft mode first
              </p>
            </div>
            <button
              onClick={handleSwitchToDraft}
              className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 bg-amber-500/20 text-amber-400 rounded-lg hover:bg-amber-500/30 transition-colors text-[11px] font-medium border border-amber-500/30"
            >
              <ArrowLeft className="h-3 w-3" />
              Switch to Draft Mode
            </button>
          </div>
        )}
      </div>

      {/* Entity Portraits */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wider">
            Entity References
          </span>
          <span className="text-[10px] text-zinc-600">
            {portraits.length} total
          </span>
        </div>
        
        {loading ? (
          <div className="flex items-center justify-center py-6">
            <div className="flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin text-zinc-500" />
              <span className="text-[11px] text-zinc-500">
                Loading entity portraits...
              </span>
            </div>
          </div>
        ) : portraits.length > 0 ? (
          <div className="grid grid-cols-3 gap-2">
            {portraits.map((portrait) => (
              <div 
                key={portrait.entityId}
                className={cn(
                  "relative rounded-lg overflow-hidden bg-zinc-900",
                  portrait.portraitUrl 
                    ? 'border border-cyan-400/30' 
                    : 'border-2 border-dashed border-zinc-700'
                )}
              >
                {portrait.portraitUrl ? (
                  <>
                    <img 
                      src={portrait.portraitUrl} 
                      alt={portrait.entityName}
                      className="w-full aspect-square object-cover"
                    />
                    <div className="absolute bottom-0 left-0 right-0 px-1.5 py-1 bg-gradient-to-t from-black/80 to-transparent">
                      <span className="text-[9px] text-zinc-300 truncate block font-medium">
                        {portrait.entityName}
                      </span>
                      <span className="text-[8px] text-zinc-500 uppercase">
                        {portrait.entityType}
                      </span>
                    </div>
                    {/* Will be sent indicator */}
                    <div className="absolute top-1 right-1 w-2 h-2 rounded-full bg-cyan-400 shadow-[0_0_4px_rgba(34,211,238,0.5)]" 
                         title="Will be sent as image_input" />
                  </>
                ) : (
                  <div className="aspect-square flex flex-col items-center justify-center p-2">
                    <AlertCircle className="h-5 w-5 text-zinc-600 mb-1" />
                    <span className="text-[9px] text-zinc-500 text-center font-medium truncate w-full">
                      {portrait.entityName}
                    </span>
                    <span className="text-[8px] text-zinc-600 mt-0.5">No portrait</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <div className="py-4 text-center">
            <p className="text-[11px] text-zinc-500">
              No entities in this beat.
            </p>
          </div>
        )}
      </div>

      {/* Error message */}
      {error && (
        <div className="flex items-start gap-2 px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/20">
          <AlertCircle className="h-3.5 w-3.5 text-red-400 shrink-0 mt-0.5" />
          <p className="text-[11px] text-red-400/80">{error}</p>
        </div>
      )}

      {/* Warning about missing portraits */}
      {!loading && missingPortraitCount > 0 && (
        <div className="flex items-start gap-2 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/20">
          <AlertCircle className="h-3.5 w-3.5 text-amber-400 shrink-0 mt-0.5" />
          <div className="min-w-0">
            <p className="text-[11px] text-amber-400/80">
              {missingPortraitCount} entity{missingPortraitCount > 1 ? 'ies' : 'y'} missing portrait{missingPortraitCount > 1 ? 's' : ''}
            </p>
            <p className="text-[10px] text-amber-400/60 mt-0.5">
              Add portraits in World → {missingPortraitCount > 1 ? 'Entities' : portraits.find(p => !p.portraitUrl)?.entityType === 'character' ? 'Characters' : 'Props'} for better consistency
            </p>
          </div>
        </div>
      )}

      {/* Generate CTA */}
      <div className="mt-auto pt-4 space-y-3">
        <button
          onClick={handleGenerateBuild}
          disabled={generating || !hasDraft}
          className={cn(
            "w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg transition-all font-medium",
            generating || !hasDraft
              ? 'bg-zinc-800 text-zinc-500 cursor-not-allowed'
              : 'bg-primary text-primary-foreground hover:bg-primary/90 shadow-[0_0_12px_rgba(57,255,20,0.2)] hover:shadow-[0_0_16px_rgba(57,255,20,0.3)]'
          )}
        >
          {generating ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span className="text-sm">Building frame...</span>
            </>
          ) : (
            <>
              <Sparkles className="h-4 w-4" />
              <span className="text-sm">Generate Build</span>
            </>
          )}
        </button>

        <p className="text-[10px] text-center text-zinc-600">
          {hasDraft 
            ? hasAllPortraits 
              ? 'High-quality generation with full entity consistency'
              : 'Generation will use available references'
            : 'Generate a draft image first'}
        </p>

        {/* Secondary actions */}
        <div className="flex items-center gap-2 pt-2">
          <button
            onClick={handleSwitchToDraft}
            className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 bg-zinc-800 text-zinc-400 rounded-lg hover:bg-zinc-700 hover:text-zinc-300 transition-colors text-[11px] font-medium"
          >
            <RefreshCw className="h-3 w-3" />
            Edit Prompt
          </button>
          <button
            onClick={handleSwitchToDraft}
            className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 bg-zinc-800 text-zinc-400 rounded-lg hover:bg-zinc-700 hover:text-zinc-300 transition-colors text-[11px] font-medium"
          >
            <ArrowLeft className="h-3 w-3" />
            Back to Draft
          </button>
        </div>
      </div>
    </div>
  );
}
