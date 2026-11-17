import { useState } from 'react';
import { ConflictAlertCard, type ConflictAlertItem, type ConflictSuggestedPatch, type ConflictWhereToFix } from './ConflictAlertCard';
import type { ReferenceStampItem, SpatialAssetRef, StarterCardItem, StoryEntityItem } from './v2Api';

type Props = {
  references: Array<{ entityId: string; label: string; role: string; assetId: string | null; stale?: boolean }>;
  styleCollage: SpatialAssetRef | null;
  locationRef: (SpatialAssetRef & { promptHint?: string }) | null;
  entityStamps: ReferenceStampItem[];
  characters: StoryEntityItem[];
  propsList: StoryEntityItem[];
  cards: StarterCardItem[];
  alerts: ConflictAlertItem[];
  busyAction: string | null;
  onBuildStyleCollage: () => Promise<void>;
  onExifRestamp: (payload: { entityId: string; label: string }) => Promise<void>;
  onValidateCards: (cards?: StarterCardItem[]) => Promise<void>;
  onApplyAlertPatch: (patch: ConflictSuggestedPatch, alert: ConflictAlertItem) => Promise<void>;
  onNavigateToFix: (where: ConflictWhereToFix) => void;
  onInspectAsset: (assetId: string | null) => void;
};

export function DestinationReferences({
  references,
  styleCollage,
  locationRef,
  entityStamps,
  characters,
  propsList,
  cards,
  alerts,
  busyAction,
  onBuildStyleCollage,
  onExifRestamp,
  onValidateCards,
  onApplyAlertPatch,
  onNavigateToFix,
  onInspectAsset,
}: Props) {
  const [labelOverrides, setLabelOverrides] = useState<Record<string, string>>({});
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const entities = [...characters, ...propsList];

  return (
    <section
      data-testid="dest-view-references"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <h3 style={{ margin: 0, color: '#f4f6fa' }}>References, Style Collage &amp; Orthogonal Cards</h3>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="splash-button"
            data-testid="ref-build-style-btn"
            disabled={busyAction === 'style-collage'}
            onClick={() => void onBuildStyleCollage().catch((e) => setErrMsg(e instanceof Error ? e.message : 'Failed'))}
          >
            {busyAction === 'style-collage' ? 'Building sheet…' : 'Build Style Collage'}
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="ref-validate-cards-btn"
            disabled={busyAction === 'validate-cards'}
            onClick={() => void onValidateCards(cards).catch((e) => setErrMsg(e instanceof Error ? e.message : 'Validation failed'))}
          >
            Validate Orthogonal Cards
          </button>
        </div>
      </div>

      {errMsg ? <p className="splash-error" role="alert" style={{ margin: 0 }}>{errMsg}</p> : null}

      {/* Style Collage + Actor-Free Location Reference */}
      <div style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
        <div
          data-testid="ref-style-collage-card"
          style={{ padding: 10, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)', display: 'grid', gap: 8 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ color: '#f4f6fa' }}>Fixed Style Collage Sheet</strong>
            <span
              data-testid="ref-style-yellow-banner"
              style={{
                background: '#ffd400',
                color: '#0b0e14',
                fontSize: 11,
                fontWeight: 700,
                padding: '2px 8px',
                borderRadius: 4,
              }}
            >
              STYLE REFERENCE - DO NOT USE
            </span>
          </div>
          {styleCollage ? (
            <img
              src={styleCollage.url}
              alt="Fixed 2x4 style collage sheet"
              data-testid="ref-style-collage-img"
              style={{ width: '100%', height: 'auto', borderRadius: 6, display: 'block' }}
            />
          ) : (
            <p style={{ margin: 0, fontSize: 13, color: '#b9c6ff' }}>Build Style Collage to generate the 2x4 reference sheet.</p>
          )}
        </div>

        <div
          data-testid="ref-location-card"
          style={{ padding: 10, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)', display: 'grid', gap: 8 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ color: '#f4f6fa' }}>Location Reference (@image1)</strong>
            <span style={{ fontSize: 11, fontWeight: 700, color: '#b5f1d1' }}>Actor-Free</span>
          </div>
          {locationRef ? (
            <>
              <img
                src={locationRef.url}
                alt="Actor-free location reference"
                data-testid="ref-location-grid-img"
                style={{ width: '100%', height: 'auto', borderRadius: 6, display: 'block' }}
              />
              {locationRef.promptHint ? (
                <p style={{ margin: 0, fontSize: 12, color: '#b9c6ff' }}>{locationRef.promptHint}</p>
              ) : null}
            </>
          ) : (
            <p style={{ margin: 0, fontSize: 13, color: '#b9c6ff' }}>Render Location Grid in Scenes to populate @image1.</p>
          )}
        </div>
      </div>

      {/* Character & Prop EXIF-1 + D9 Restamp Controls */}
      <div
        data-testid="ref-exif-restamp-panel"
        style={{ padding: 12, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)', display: 'grid', gap: 8 }}
      >
        <strong style={{ color: '#f4f6fa' }}>Character &amp; Prop EXIF-1 / D9 Restamp</strong>
        {entities.length ? (
          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
            {entities.map((ent) => {
              const stamp = entityStamps.find((s) => s.entityId === ent.entityId);
              const draftLabel = labelOverrides[ent.entityId] ?? stamp?.label ?? ent.name;
              return (
                <li
                  key={ent.entityId}
                  data-testid={`ref-entity-${ent.entityId}`}
                  style={{
                    padding: 10,
                    borderRadius: 8,
                    background: '#0b1020',
                    border: '1px solid rgba(155,170,255,0.18)',
                    display: 'grid',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ color: '#f4f6fa', fontWeight: 600 }}>
                      {ent.name} · <small style={{ color: '#b9c6ff' }}>{ent.role}</small>
                    </span>
                    {stamp ? (
                      <span data-testid={`ref-exif-badge-${ent.entityId}`} style={{ fontSize: 12, color: '#b5f1d1' }}>
                        EXIF Orientation: {stamp.orientation} · Label: {stamp.label}
                      </span>
                    ) : null}
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                    <input
                      type="text"
                      aria-label={`D9 restamp label for ${ent.name}`}
                      value={draftLabel}
                      data-testid={`ref-restamp-input-${ent.entityId}`}
                      onChange={(e) => setLabelOverrides((prev) => ({ ...prev, [ent.entityId]: e.target.value }))}
                      style={{ flex: '1 1 160px', minWidth: 0, background: '#05070b', color: '#f4f6fa', border: '1px solid rgba(155,170,255,0.35)', borderRadius: 6, padding: '6px 8px' }}
                    />
                    <button
                      type="button"
                      className="cc-btn-quiet"
                      data-testid={`ref-restamp-btn-${ent.entityId}`}
                      disabled={busyAction === `restamp-${ent.entityId}`}
                      onClick={() => void onExifRestamp({ entityId: ent.entityId, label: draftLabel })}
                    >
                      {stamp ? 'D9 Restamp' : 'Stamp EXIF-1'}
                    </button>
                  </div>
                  {stamp?.url ? (
                    <img
                      src={stamp.url}
                      alt={`Stamped reference for ${stamp.label}`}
                      data-testid={`ref-stamp-img-${ent.entityId}`}
                      style={{ width: 140, height: 'auto', borderRadius: 6, display: 'block' }}
                    />
                  ) : null}
                </li>
              );
            })}
          </ul>
        ) : (
          <p style={{ margin: 0, fontSize: 13, color: '#b9c6ff' }}>No cast or props indexed yet.</p>
        )}
      </div>

      {/* Orthogonal Card Conflict Alerts */}
      <div
        data-testid="ref-orthogonal-panel"
        style={{ padding: 12, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)', display: 'grid', gap: 8 }}
      >
        <strong style={{ color: '#f4f6fa' }}>
          Orthogonal Cards ({cards.length}) · Conflict Alerts ({alerts.length})
        </strong>
        {alerts.length > 0 ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {alerts.map((alert) => (
              <ConflictAlertCard
                key={alert.alertId ?? alert.noticeId ?? alert.code}
                alert={alert}
                onNavigateToFix={onNavigateToFix}
                onApplyPatch={onApplyAlertPatch}
              />
            ))}
          </div>
        ) : (
          <p data-testid="ref-orthogonal-clean" style={{ margin: 0, fontSize: 13, color: '#b5f1d1' }}>
            {cards.length > 0 ? 'All orthogonal axes clean (0 conflicts).' : 'Synthesize starter cards on Overview to inspect orthogonal axes.'}
          </p>
        )}
      </div>

      {references.length ? (
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
          {references.map((ref) => (
            <li
              key={`${ref.entityId}-${ref.role}`}
              style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: 10, borderRadius: 8, background: '#0f1529', border: '1px solid rgba(155,170,255,0.2)' }}
            >
              <div>
                <strong style={{ color: '#f4f6fa' }}>{ref.label}</strong> · <span style={{ color: '#b9c6ff' }}>{ref.role}</span>
                {ref.stale ? <span style={{ marginLeft: 8, fontSize: 12, color: '#ffd58a' }}>Out of date</span> : null}
              </div>
              <button type="button" className="cc-btn-quiet" onClick={() => onInspectAsset(ref.assetId)}>
                Inspect reference
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
