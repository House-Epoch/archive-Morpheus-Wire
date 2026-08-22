import { useMorpheusStore } from '../store';
import {
  Users,
  MapPin,
  Package,
  LayoutGrid,
  Play,
  Check,
  Clock,
  AlertCircle,
} from 'lucide-react';
import type { Entity } from '../types';
import { isTabInteractive, isTabPopulated, projectTabsForScopes, tabUnlockHint } from '../lib/projectTabs';

type CastPanelEntity = Entity & { type: 'cast' | 'cast_variant' };

type CastStateCard = {
  key: string;
  tag: string;
  name: string;
  description: string;
  imageUrl?: string | null;
  status: string;
  isBase: boolean;
};

function entityMetadata(entity: Entity): Record<string, unknown> {
  return entity.metadata && typeof entity.metadata === 'object'
    ? entity.metadata
    : {};
}

function castVariantParentId(entity: CastPanelEntity): string {
  const metadata = entityMetadata(entity);
  return String(
    entity.parentId ||
      metadata.parentId ||
      metadata.parent_cast_id ||
      entity.id.split(':')[0] ||
      '',
  ).trim();
}

function castVariantTag(entity: CastPanelEntity): string {
  const metadata = entityMetadata(entity);
  const raw = entity.tag || metadata.tag || metadata.state_tag || entity.id.split(':')[1] || '';
  return String(raw).trim();
}

function statusLabel(status: string): string {
  if (status === 'complete' || status === 'ready') return 'Ready';
  if (status === 'generating') return 'Generating';
  if (status === 'skipped') return 'Skipped';
  if (status === 'error') return 'Error';
  return 'Pending';
}

export function LeftPanel() {
  const {
    activeTab,
    setActiveTab,
    entities,
    storyboardFrames,
    timelineFrames,
    comicPages,
    scriptText,
    outlinePackage,
    scriptsPackage,
    currentProject,
    skeletonPlan,
    reports,
  } = useMorpheusStore();

  // The strip a comic actually needs: Pages, and no Frames or Video. This read
  // the film-shaped PROJECT_TABS default, so every project got the film strip
  // no matter what it ships -- a comic was offered a Frames tab its pipeline
  // never renders into and a Video tab reading `timelineFrames[].videoUrl`
  // that a comic never populates, while Pages, the only thing it makes, had no
  // tab at all. DetailPanel has derived its strip from the scopes since the
  // Pages tab existed; this panel and MobileDetailView were left behind.
  const tabs = projectTabsForScopes(currentProject?.projectScopes);

  const cast = entities.filter((e): e is Entity & { type: 'cast' } => e.type === 'cast');
  // Cast panel includes both base cast members and their per-state-tag
  // variant rows (cast_variant) so each clothing/condition variant
  // renders as its own card next to the base. Variants carry a parentId
  // pointing back at the base cast so the panel can group/sort them.
  const castPanelEntities = entities.filter(
    (e): e is Entity & { type: 'cast' | 'cast_variant' } =>
      e.type === 'cast' || e.type === 'cast_variant',
  );
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'complete':
      case 'approved':
      case 'ready':
        return <Check size={12} style={{ color: 'var(--success)' }} />;
      case 'generating':
        return <Clock size={12} style={{ color: 'var(--accent)' }} />;
      case 'error':
      case 'skipped':
        return <AlertCircle size={12} style={{ color: 'var(--error)' }} />;
      default:
        return null;
    }
  };

  const renderCastStateCard = (card: CastStateCard) => {
    const hasImage = Boolean(card.imageUrl);
    const displayName = `${card.name} - ${card.tag.replace(/_/g, ' ')}`;
    return (
      <div
        key={card.key}
        className={`entity-card entity-card-cast cast-state-card ${hasImage ? 'has-image' : 'no-image'} ${card.isBase ? 'is-base-state' : 'is-variant'}`.trim()}
        data-state-tag={card.tag}
        data-state-status={card.status}
      >
        <div className="entity-card-image cast">
          {hasImage ? (
            <img
              src={card.imageUrl || undefined}
              alt={displayName}
              className="entity-card-img-cast"
              loading="lazy"
            />
          ) : (
            <div className="entity-card-empty-state" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', background: 'var(--bg-tertiary)' }}>
              <Users size={card.isBase ? 32 : 28} style={{ color: 'var(--text-muted)', opacity: card.isBase ? 1 : 0.65 }} />
            </div>
          )}
          {hasImage && (
            <>
              <div className="entity-card-name-pill">
                <span>{displayName}</span>
              </div>
              <div className="entity-card-overlay">
                <div className="entity-card-overlay-header">
                  <span className="entity-card-name entity-card-name-overlay">{displayName}</span>
                  {getStatusIcon(card.status)}
                </div>
                <span className="entity-card-type entity-card-type-overlay">
                  Cast state - {statusLabel(card.status)}
                </span>
                <div className="entity-card-tag-strip">
                  <span className="entity-card-tag is-active">{card.tag.replace(/_/g, ' ')}</span>
                </div>
                {card.description && (
                  <p className="entity-card-story-summary entity-card-story-summary-overlay">{card.description}</p>
                )}
              </div>
            </>
          )}
        </div>
        {!hasImage && (
          <div className="entity-card-info">
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
              <span className="entity-card-name">{displayName}</span>
              {getStatusIcon(card.status)}
            </div>
            <span className="entity-card-type">Cast state - {statusLabel(card.status)}</span>
            <div className="entity-card-tag-strip" style={{ marginTop: 6 }}>
              <span className="entity-card-tag is-active">{card.tag.replace(/_/g, ' ')}</span>
            </div>
            <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '6px', lineHeight: 1.4 }}>
              {card.description}
            </p>
          </div>
        )}
      </div>
    );
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'outline': {
        return (
          <div className="left-idea-summary">
            <p>{currentProject?.description || 'Your idea will show up here.'}</p>
            <div>
              <span>{cast.length} cast</span>
              <span>{locations.length} locations</span>
              <span>{props.length} props</span>
            </div>
          </div>
        );
      }

      case 'script':
      case 'cut': {
        const beatCount = skeletonPlan?.outlineSections?.reduce((total, section) => (
          section.kind === 'beats' && Array.isArray(section.items)
            ? total + section.items.length
            : total
        ), 0) ?? 0;
        const sceneCount = skeletonPlan?.scenes?.length ?? 0;
        // A trailer is measured in shots, not beats of a script — the cut
        // phase is a selection, so the unit it counts has a different name.
        const isCut = activeTab === 'cut';
        const unit = isCut ? 'shot' : 'beat';
        return (
          <div className="left-script-brief">
            <span>{isCut ? 'Cut' : 'Script'}</span>
            <strong>
              {beatCount > 0
                ? `${beatCount} ${unit}${beatCount === 1 ? '' : 's'}`
                : sceneCount > 0
                  ? `${sceneCount} scene${sceneCount === 1 ? '' : 's'}`
                  : `Preparing ${unit}s`}
            </strong>
            <p>
              {scriptText || beatCount > 0 || sceneCount > 0
                ? `Structured review is available in the ${isCut ? 'cut' : 'script'} workspace.`
                : `${isCut ? 'Cut' : 'Script'} material will appear after the ${isCut ? 'cut' : 'writing'} pass lands.`}
            </p>
          </div>
        );
      }

      case 'cast': {
        const explicitVariants = castPanelEntities.filter((member): member is CastPanelEntity & { type: 'cast_variant' } => member.type === 'cast_variant');
        const renderedVariantIds = new Set<string>();
        return (
          <div className="cast-state-panel">
            {cast.map((member) => {
              const linkedVariants = explicitVariants.filter((variant) => castVariantParentId(variant) === member.id);
              linkedVariants.forEach((variant) => renderedVariantIds.add(variant.id));
              const stateCards = new Map<string, CastStateCard>();
              stateCards.set('base', {
                key: `${member.id}:base`,
                tag: 'base',
                name: member.name,
                description: member.description || member.storySummary || '',
                imageUrl: member.thumbnailUrl || member.imageUrl,
                status: member.status,
                isBase: true,
              });
              (member.stateVariants ?? []).forEach((variant) => {
                if (!variant.tag || variant.tag === 'base') return;
                stateCards.set(variant.tag, {
                  key: `${member.id}:${variant.tag}`,
                  tag: variant.tag,
                  name: member.name,
                  description: variant.description || '',
                  imageUrl: variant.imageUrl,
                  status: variant.status,
                  isBase: false,
                });
              });
              linkedVariants.forEach((variant) => {
                const tag = castVariantTag(variant);
                if (!tag || tag === 'base') return;
                stateCards.set(tag, {
                  key: variant.id,
                  tag,
                  name: member.name,
                  description: variant.description || variant.storySummary || '',
                  imageUrl: variant.thumbnailUrl || variant.imageUrl,
                  status: variant.status,
                  isBase: false,
                });
              });
              const cards = Array.from(stateCards.values()).sort((a, b) => {
                if (a.tag === 'base') return -1;
                if (b.tag === 'base') return 1;
                return a.tag.localeCompare(b.tag);
              });
              return (
                <section key={member.id} className="cast-state-group">
                  <div className="cast-state-group-header">
                    <div className="cast-state-group-avatar">
                      {member.thumbnailUrl || member.imageUrl ? (
                        <img src={member.thumbnailUrl || member.imageUrl} alt={member.name} loading="lazy" />
                      ) : (
                        <Users size={20} style={{ color: 'var(--text-muted)' }} />
                      )}
                    </div>
                    <div className="cast-state-group-copy">
                      <span className="entity-card-name">{member.name}</span>
                      <span className="entity-card-type">
                        {cards.length} state{cards.length === 1 ? '' : 's'}
                      </span>
                    </div>
                    {getStatusIcon(member.status)}
                  </div>
                  <div className="entity-grid entity-grid-cast cast-state-cards">
                    {cards.map(renderCastStateCard)}
                  </div>
                </section>
              );
            })}
            {explicitVariants.filter((variant) => !renderedVariantIds.has(variant.id)).map((variant) => {
              const tag = castVariantTag(variant) || 'variant';
              return renderCastStateCard({
                key: variant.id,
                tag,
                name: String(entityMetadata(variant).parent_name || variant.name || castVariantParentId(variant) || 'Cast'),
                description: variant.description || variant.storySummary || '',
                imageUrl: variant.thumbnailUrl || variant.imageUrl,
                status: variant.status,
                isBase: false,
              });
            })}
            <div 
              className="entity-card"
              style={{ 
                display: 'flex', 
                alignItems: 'center', 
                justifyContent: 'center',
                minHeight: '200px',
                border: '2px dashed var(--border-subtle)',
                background: 'transparent'
              }}
            >
              <div style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                <Users size={24} style={{ margin: '0 auto 8px' }} />
                <span style={{ fontSize: '13px' }}>Add cast member</span>
              </div>
            </div>
          </div>
        );
      }

      case 'locations':
        return (
          <div className="entity-grid entity-grid-wide">
            {locations.map((location) => {
              const hasImage = Boolean(location.thumbnailUrl || location.imageUrl);
              return (
                <div
                  key={location.id}
                  className={`entity-card entity-card-wide ${hasImage ? 'has-image' : 'no-image'}`.trim()}
                >
                  <div className="entity-card-image wide">
                    {hasImage ? (
                      <img src={location.thumbnailUrl || location.imageUrl} alt={location.name} loading="lazy" />
                    ) : (
                      <div className="entity-card-empty-state" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', background: 'var(--bg-tertiary)' }}>
                        <MapPin size={32} style={{ color: 'var(--text-muted)' }} />
                      </div>
                    )}
                    {hasImage && (
                      <div className="entity-card-overlay">
                        <div className="entity-card-overlay-header">
                          <span className="entity-card-name entity-card-name-overlay">{location.name}</span>
                          {getStatusIcon(location.status)}
                        </div>
                        <span className="entity-card-type entity-card-type-overlay">Location</span>
                        {location.description && (
                          <p className="entity-card-story-summary entity-card-story-summary-overlay">{location.description}</p>
                        )}
                      </div>
                    )}
                  </div>
                  {!hasImage && (
                    <div className="entity-card-info">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                        <span className="entity-card-name">{location.name}</span>
                        {getStatusIcon(location.status)}
                      </div>
                      <span className="entity-card-type">Location</span>
                      <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '6px', lineHeight: 1.4 }}>
                        {location.description}
                      </p>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        );

      case 'props':
        return (
          <div className="entity-grid">
            {props.length > 0 ? (
              props.map((prop) => {
                const hasImage = Boolean(prop.thumbnailUrl || prop.imageUrl);
                return (
                  <div
                    key={prop.id}
                    className={`entity-card entity-card-prop ${hasImage ? 'has-image' : 'no-image'}`.trim()}
                  >
                    <div className="entity-card-image prop">
                      {hasImage ? (
                        <img src={prop.thumbnailUrl || prop.imageUrl} alt={prop.name} loading="lazy" />
                      ) : (
                        <div className="entity-card-empty-state" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', background: 'var(--bg-tertiary)' }}>
                          <Package size={32} style={{ color: 'var(--text-muted)' }} />
                        </div>
                      )}
                      {hasImage && (
                        <div className="entity-card-overlay">
                          <div className="entity-card-overlay-header">
                            <span className="entity-card-name entity-card-name-overlay">{prop.name}</span>
                            {getStatusIcon(prop.status)}
                          </div>
                          <span className="entity-card-type entity-card-type-overlay">Prop</span>
                          {prop.description && (
                            <p className="entity-card-story-summary entity-card-story-summary-overlay">{prop.description}</p>
                          )}
                        </div>
                      )}
                    </div>
                    {!hasImage && (
                      <div className="entity-card-info">
                        <span className="entity-card-name">{prop.name}</span>
                        <span className="entity-card-type">Prop</span>
                      </div>
                    )}
                  </div>
                );
              })
            ) : (
              <div style={{ 
                gridColumn: '1 / -1',
                textAlign: 'center', 
                padding: '40px 20px', 
                color: 'var(--text-secondary)',
                background: 'var(--bg-primary)',
                borderRadius: '12px',
                border: '1px dashed var(--border-subtle)'
              }}>
                <Package size={32} style={{ margin: '0 auto 12px', opacity: 0.5 }} />
                <p>No props yet.</p>
                <p style={{ fontSize: '13px', marginTop: '8px' }}>
                  Props will be identified during the script and frame-planning pass.
                </p>
              </div>
            )}
          </div>
        );

      case 'storyboard':
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="storyboard-grid" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}>
              {storyboardFrames.map((frame) => (
                <div key={frame.id} className="storyboard-panel">
                  {frame.thumbnailUrl || frame.imageUrl ? (
                    <img src={frame.thumbnailUrl || frame.imageUrl} alt={frame.description} loading="lazy" />
                  ) : (
                    <div style={{ 
                      display: 'flex', 
                      alignItems: 'center', 
                      justifyContent: 'center',
                      height: '100%',
                      background: 'var(--bg-tertiary)'
                    }}>
                      <LayoutGrid size={32} style={{ color: 'var(--text-muted)' }} />
                    </div>
                  )}
                  <div className="storyboard-panel-caption">
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span>Frame {frame.sequence}</span>
                      <span style={{ color: 'var(--text-secondary)' }}>{frame.description}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        );

      case 'video':
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="video-player">
              <div style={{ 
                display: 'flex', 
                alignItems: 'center', 
                justifyContent: 'center',
                height: '100%',
                background: 'var(--bg-tertiary)',
                flexDirection: 'column',
                gap: '16px'
              }}>
                <Play size={48} style={{ color: 'var(--text-muted)' }} />
                <p style={{ color: 'var(--text-secondary)', fontSize: '14px' }}>
                  Video preview will appear here after generation
                </p>
              </div>
            </div>
            <div style={{ display: 'flex', gap: '12px' }}>
              <button className="btn-accent" style={{ flex: 1 }}>
                <Play size={16} style={{ marginRight: '8px' }} />
                Play Preview
              </button>
              <button className="btn-secondary">
                Export
              </button>
            </div>
          </div>
        );

      default:
        return null;
    }
  };

  return (
    <div className="left-panel" data-tour="left-panel">
      <div className="panel-header">
        <h3 className="panel-title">{currentProject?.name}</h3>
        <p className="panel-subtitle">
          {currentProject?.status.replace(/_/g, ' ')}
        </p>
      </div>
      
      <div className="tabs-container">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          // Tabs whose upstream phase hasn't produced content yet
          // render muted AND disabled, so the user can see the
          // upcoming step in the bar but cannot click into an empty
          // surface. The active tab keeps its bright treatment even
          // if it momentarily de-populates (e.g. mid-resync) so the
          // current view doesn't visually flicker.
          const populated = isTabPopulated(tab.id, {
            projectStatus: currentProject?.status,
            scopes: currentProject?.projectScopes,
            skeletonPlan,
            scriptText,
            outlinePackage,
            scriptsPackage,
            cast,
            locations,
            props,
            storyboardFrames,
            timelineFrames,
            comicPages,
            finalExport: reports?.finalExport ?? null,
          });
          const isActive = activeTab === tab.id;
          const interactive = isTabInteractive(tab.id, currentProject?.status, populated);
          const className = `tab${isActive ? ' active' : ''}${interactive ? '' : ' is-muted'}`;
          return (
            <button
              key={tab.id}
              type="button"
              className={className}
              onClick={() => {
                if (interactive) setActiveTab(tab.id);
              }}
              disabled={!interactive}
              aria-disabled={!interactive}
              data-populated={populated ? 'true' : 'false'}
              title={interactive ? tab.label : tabUnlockHint(tab.id)}
            >
              <Icon size={12} style={{ marginRight: '4px', display: 'inline' }} />
              {tab.label}
            </button>
          );
        })}
      </div>
      
      <div className="panel-content">
        {renderContent()}
      </div>
    </div>
  );
}
