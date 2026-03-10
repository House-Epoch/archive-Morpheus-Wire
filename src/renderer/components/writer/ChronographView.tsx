/**
 * ChronographView — CLR-020/021/023
 * Tension visualization, narrative swimlanes, character arcs, thematic threads.
 */
import { useEffect, useState } from 'react';
import { Card } from '../shared/Card';
import { api } from '../../ipc/renderer-api';
import { TensionCurve } from './chronograph/TensionCurve';
import { NarrativeSwimlane } from './chronograph/NarrativeSwimlane';
import { CharacterArcPanel } from './chronograph/CharacterArcPanel';
import { MorpheusChatbox } from './MorpheusChatbox';
import type {
  TensionPoint, NarrativeAnchor, NarrativeProfileBeat,
  CharacterArc, ThematicThread, EmotionalSlice,
} from '../../types/electron';

type ChronoTab = 'tension' | 'structure' | 'arcs' | 'themes';

export function ChronographView() {
  const [activeTab, setActiveTab] = useState<ChronoTab>('tension');
  const [tension, setTension] = useState<TensionPoint[]>([]);
  const [anchors, setAnchors] = useState<NarrativeAnchor[]>([]);
  const [profile, setProfile] = useState<NarrativeProfileBeat[]>([]);
  const [arcs, setArcs] = useState<CharacterArc[]>([]);
  const [threads, setThreads] = useState<ThematicThread[]>([]);
  const [emotions, setEmotions] = useState<EmotionalSlice[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const [t, a, p, ca, th, em] = await Promise.all([
          api.narrative.tensionCurve(),
          api.narrative.anchors(),
          api.narrative.profile(),
          api.narrative.characterArcs(),
          api.narrative.thematicThreads(),
          api.narrative.emotionalThroughline(),
        ]);
        setTension(t);
        setAnchors(a);
        setProfile(p);
        setArcs(ca);
        setThreads(th);
        setEmotions(em);
      } catch { /* empty data on error */ }
      setLoading(false);
    };
    load();
  }, []);

  const tabs: { id: ChronoTab; label: string }[] = [
    { id: 'tension', label: 'Tension' },
    { id: 'structure', label: 'Structure' },
    { id: 'arcs', label: 'Character Arcs' },
    { id: 'themes', label: 'Themes' },
  ];

  const hasData = tension.length > 0 || profile.length > 0 || arcs.length > 0 || threads.length > 0;

  return (
    <div>
      {/* Tab bar */}
      <div className="flex gap-1 mb-4 border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-2 text-xs font-medium transition-colors ${
              activeTab === tab.id
                ? 'text-accent border-b-2 border-accent'
                : 'text-text-muted hover:text-text-secondary'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading ? (
        <p className="text-sm text-text-muted py-8 text-center">Loading narrative data...</p>
      ) : !hasData ? (
        <Card className="flex flex-col items-center justify-center py-12">
          <div className="text-3xl mb-3 text-text-muted">&#128200;</div>
          <h3 className="text-base font-semibold text-text-primary mb-1">No Narrative Data</h3>
          <p className="text-sm text-text-muted text-center max-w-md">
            Run the narrative engine to generate tension curves, character arcs, and story structure analysis.
          </p>
        </Card>
      ) : (
        <>
          {activeTab === 'tension' && (
            <div className="space-y-4">
              <Card>
                <h4 className="text-sm font-semibold text-text-primary mb-3">Tension Curve</h4>
                <TensionCurve data={tension} anchors={anchors} />
              </Card>
              {emotions.length > 0 && (
                <Card>
                  <h4 className="text-sm font-semibold text-text-primary mb-3">Emotional Throughline</h4>
                  <div className="flex gap-1 h-24">
                    {emotions.map((e, i) => {
                      const total = e.hostile + e.warm + e.tense + e.fearful + e.playful + e.reverent + e.neutral;
                      if (total === 0) return <div key={i} className="flex-1 bg-bg-tertiary rounded" />;
                      const segments = [
                        { val: e.hostile / total, color: '#ef4444' },
                        { val: e.tense / total, color: '#f59e0b' },
                        { val: e.fearful / total, color: '#8b5cf6' },
                        { val: e.warm / total, color: '#10b981' },
                        { val: e.playful / total, color: '#06b6d4' },
                        { val: e.reverent / total, color: '#6366f1' },
                        { val: e.neutral / total, color: '#6b7280' },
                      ].filter((s) => s.val > 0);

                      let yOffset = 0;
                      return (
                        <div key={i} className="flex-1 flex flex-col-reverse rounded overflow-hidden" title={`${(e.position_pct * 100).toFixed(0)}% — ${e.dominant_emotion ?? 'mixed'}`}>
                          {segments.map((seg, j) => {
                            const h = seg.val * 100;
                            yOffset += h;
                            return (
                              <div key={j} style={{ height: `${h}%`, backgroundColor: seg.color, opacity: 0.7 }} />
                            );
                          })}
                        </div>
                      );
                    })}
                  </div>
                  <div className="flex gap-3 mt-2 text-[10px] text-text-muted">
                    {[
                      { label: 'Hostile', color: '#ef4444' },
                      { label: 'Tense', color: '#f59e0b' },
                      { label: 'Fearful', color: '#8b5cf6' },
                      { label: 'Warm', color: '#10b981' },
                      { label: 'Playful', color: '#06b6d4' },
                      { label: 'Reverent', color: '#6366f1' },
                    ].map((e) => (
                      <span key={e.label} className="flex items-center gap-1">
                        <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: e.color }} />
                        {e.label}
                      </span>
                    ))}
                  </div>
                </Card>
              )}
            </div>
          )}

          {activeTab === 'structure' && (
            <div className="space-y-4">
              <Card>
                <h4 className="text-sm font-semibold text-text-primary mb-3">Story Structure</h4>
                <NarrativeSwimlane beats={profile} />
              </Card>
              {anchors.length > 0 && (
                <Card>
                  <h4 className="text-sm font-semibold text-text-primary mb-3">Narrative Anchors</h4>
                  <div className="space-y-2">
                    {anchors.map((a, i) => (
                      <div key={i} className="flex items-start gap-3 text-xs">
                        <span className="shrink-0 px-2 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20">
                          {a.anchor_type}
                        </span>
                        <div>
                          <span className="text-text-primary font-medium">{a.label}</span>
                          {a.description && (
                            <p className="text-text-muted mt-0.5">{a.description.slice(0, 120)}</p>
                          )}
                        </div>
                        {a.story_pct != null && (
                          <span className="shrink-0 text-text-muted ml-auto">
                            {(a.story_pct * 100).toFixed(0)}%
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </Card>
              )}
            </div>
          )}

          {activeTab === 'arcs' && (
            <Card>
              <h4 className="text-sm font-semibold text-text-primary mb-3">Character Arcs</h4>
              <CharacterArcPanel arcs={arcs} />
            </Card>
          )}

          {activeTab === 'themes' && (
            <Card>
              <h4 className="text-sm font-semibold text-text-primary mb-3">Thematic Threads</h4>
              {threads.length === 0 ? (
                <p className="text-sm text-text-muted">No thematic threads detected.</p>
              ) : (
                <div className="space-y-3">
                  {threads.map((t, i) => (
                    <div key={i} className="border border-border rounded-lg p-3">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-sm font-medium text-text-primary">{t.theme_name}</span>
                        {t.peak_pct != null && (
                          <span className="text-[10px] text-text-muted">Peak: {(t.peak_pct * 100).toFixed(0)}%</span>
                        )}
                      </div>
                      {t.description && (
                        <p className="text-xs text-text-secondary mb-1">{t.description.slice(0, 200)}</p>
                      )}
                      {t.characters_embodying && (
                        <p className="text-[10px] text-text-muted">Characters: {t.characters_embodying}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}
        </>
      )}

      {/* Morpheus Chatbox */}
      <div className="mt-6">
        <MorpheusChatbox />
      </div>
    </div>
  );
}
