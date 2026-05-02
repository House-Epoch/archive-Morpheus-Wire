import { useMorpheusStore } from '../store';
import { 
  FileText, 
  Scroll, 
  Users, 
  MapPin, 
  Package, 
  LayoutGrid, 
  Play,
  Check,
  Clock,
  AlertCircle
} from 'lucide-react';
import type { TabType, Entity } from '../types';
import { SceneOutlineCard } from './SceneOutlineCard';

const tabs: { id: TabType; label: string; icon: React.ElementType }[] = [
  { id: 'outline', label: 'Outline', icon: FileText },
  { id: 'script', label: 'Script', icon: Scroll },
  { id: 'cast', label: 'Cast', icon: Users },
  { id: 'locations', label: 'Locations', icon: MapPin },
  { id: 'props', label: 'Props', icon: Package },
  { id: 'storyboard', label: 'Storyboard', icon: LayoutGrid },
  { id: 'video', label: 'Video', icon: Play },
];

// Decide whether a tab carries any content yet. Drives the muted-tab
// styling so tabs whose phase hasn't run still render (the user can
// see them in the bar) but read as "not yet" rather than empty
// states they could click into pointlessly. Truthy = bright; falsy =
// muted + low-opacity.
type TabPopulationContext = {
  skeletonPlan: { scenes?: Array<unknown>; markdown?: string | null } | null | undefined;
  scriptText: string | null | undefined;
  cast: Array<unknown>;
  locations: Array<unknown>;
  props: Array<unknown>;
  storyboardFrames: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }>;
  timelineFrames: Array<{ imageUrl?: string | null; videoUrl?: string | null }>;
  finalExport: string | null | undefined;
};

function isTabPopulated(tabId: TabType, ctx: TabPopulationContext): boolean {
  switch (tabId) {
    case 'outline': {
      const scenes = ctx.skeletonPlan?.scenes ?? [];
      return Array.isArray(scenes) && scenes.length > 0
        ? true
        : Boolean((ctx.skeletonPlan?.markdown ?? '').trim());
    }
    case 'script':
      return Boolean((ctx.scriptText ?? '').trim());
    case 'cast':
      return ctx.cast.length > 0;
    case 'locations':
      return ctx.locations.length > 0;
    case 'props':
      return ctx.props.length > 0;
    case 'storyboard':
      return ctx.storyboardFrames.some((f) => f.imageUrl || f.thumbnailUrl);
    case 'video':
      return Boolean(ctx.finalExport) || ctx.timelineFrames.some((f) => f.videoUrl);
    default:
      return true;
  }
}

export function LeftPanel() {
  const {
    activeTab,
    setActiveTab,
    entities,
    storyboardFrames,
    timelineFrames,
    scriptText,
    currentProject,
    skeletonPlan,
    reports,
  } = useMorpheusStore();

  // Cast panel includes both base cast members and their per-state-tag
  // variant rows (cast_variant) so each clothing/condition variant
  // renders as its own card next to the base. Variants carry a parentId
  // pointing back at the base cast so the panel can group/sort them.
  const cast = entities.filter(
    (e): e is Entity & { type: 'cast' | 'cast_variant' } =>
      e.type === 'cast' || e.type === 'cast_variant',
  );
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'complete':
      case 'approved':
        return <Check size={12} style={{ color: 'var(--success)' }} />;
      case 'generating':
        return <Clock size={12} style={{ color: 'var(--accent)' }} />;
      case 'error':
        return <AlertCircle size={12} style={{ color: 'var(--error)' }} />;
      default:
        return null;
    }
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'outline':
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="skeleton-viewer">
              {skeletonPlan ? (
                skeletonPlan.scenes.map((scene) => (
                  <SceneOutlineCard key={scene.id} scene={scene} entities={entities} compact />
                ))
              ) : (
                <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-secondary)' }}>
                  <p>No outline generated yet.</p>
                  <p style={{ fontSize: '13px', marginTop: '8px' }}>
                    The agent will create a scene breakdown based on your concept.
                  </p>
                </div>
              )}
            </div>
          </div>
        );

      case 'script':
        return (
          <div style={{ fontFamily: 'IBM Plex Serif, serif', lineHeight: 1.7 }}>
            <div style={{ 
              background: 'var(--bg-primary)', 
              padding: '20px', 
              borderRadius: '12px',
              border: '1px solid var(--border-subtle)'
            }}>
              <p style={{ 
                textAlign: 'center', 
                textTransform: 'uppercase',
                letterSpacing: '0.1em',
                fontSize: '12px',
                marginBottom: '24px',
                color: 'var(--text-muted)'
              }}>
                {currentProject?.name || 'UNTITLED'}
              </p>
              
              <div style={{ marginBottom: '24px' }}>
                <p style={{ 
                  textTransform: 'uppercase',
                  fontSize: '13px',
                  color: 'var(--text-muted)',
                  marginBottom: '8px'
                }}>
                  FADE IN:
                </p>
                <p style={{ 
                  textTransform: 'uppercase',
                  fontSize: '13px',
                  color: 'var(--text-muted)'
                }}>
                  EXT. COASTAL ROAD - DUSK
                </p>
              </div>

              <div style={{ marginBottom: '16px' }}>
                <p style={{ marginBottom: '12px' }}>
                  A vintage sedan winds along the cliffside road. The lighthouse looms in the distance, 
                  its beam cutting through the gathering fog.
                </p>
              </div>

              <div style={{ marginBottom: '16px' }}>
                <p style={{ textTransform: 'uppercase', fontSize: '13px', marginBottom: '8px' }}>
                  Elena (V.O.)
                </p>
                <p style={{ marginLeft: '24px' }}>
                  They said he hasn't spoken to anyone in fifteen years.
                </p>
              </div>

              <div style={{ marginBottom: '16px' }}>
                <p style={{ 
                  textTransform: 'uppercase',
                  fontSize: '13px',
                  color: 'var(--text-muted)'
                }}>
                  INT. CAR - CONTINUOUS
                </p>
              </div>

              <div>
                <p>
                  ELENA VOSS (30s), determined eyes fixed on the road ahead, grips the steering wheel.
                  Her phone buzzes. She ignores it.
                </p>
              </div>
            </div>
          </div>
        );

      case 'cast':
        return (
          <div className="entity-grid entity-grid-cast">
            {cast.map((member) => {
              const hasImage = Boolean(member.thumbnailUrl || member.imageUrl);
              const isVariant = member.type === 'cast_variant';
              // Tags shown on the hover overlay:
              //   - Base cast: list every declared state_variant tag.
              //   - Variant card: highlight its own tag (active) so the
              //     operator can spot which state this card represents.
              const variantOwnTag =
                isVariant && (member.metadata as Record<string, unknown> | undefined)?.tag
                  ? String((member.metadata as Record<string, unknown>).tag)
                  : null;
              const tagChips: Array<{ label: string; active: boolean }> = isVariant
                ? variantOwnTag
                  ? [{ label: variantOwnTag.replace(/_/g, ' '), active: true }]
                  : []
                : (member.stateVariants ?? []).map((v) => ({
                    label: v.tag.replace(/_/g, ' '),
                    active: false,
                  }));
              return (
                <div
                  key={member.id}
                  className={`entity-card entity-card-cast ${hasImage ? 'has-image' : 'no-image'} ${isVariant ? 'is-variant' : ''}`.trim()}
                >
                  <div className="entity-card-image cast">
                    {hasImage ? (
                      <img
                        src={member.thumbnailUrl || member.imageUrl}
                        alt={member.name}
                        className="entity-card-img-cast"
                        loading="lazy"
                      />
                    ) : (
                      <div className="entity-card-empty-state" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', background: 'var(--bg-tertiary)' }}>
                        <Users size={32} style={{ color: 'var(--text-muted)' }} />
                      </div>
                    )}
                    {hasImage && (
                      <div className="entity-card-overlay">
                        <div className="entity-card-overlay-header">
                          <span className="entity-card-name entity-card-name-overlay">{member.name}</span>
                          {getStatusIcon(member.status)}
                        </div>
                        <span className="entity-card-type entity-card-type-overlay">
                          {isVariant ? 'Cast variant' : 'Cast'}
                        </span>
                        {tagChips.length > 0 && (
                          <div className="entity-card-tag-strip">
                            {tagChips.map((chip) => (
                              <span
                                key={chip.label}
                                className={`entity-card-tag ${chip.active ? 'is-active' : ''}`.trim()}
                              >
                                {chip.label}
                              </span>
                            ))}
                          </div>
                        )}
                        {member.description && (
                          <p className="entity-card-story-summary entity-card-story-summary-overlay">{member.description}</p>
                        )}
                      </div>
                    )}
                  </div>
                  {!hasImage && (
                    <div className="entity-card-info">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                        <span className="entity-card-name">{member.name}</span>
                        {getStatusIcon(member.status)}
                      </div>
                      <span className="entity-card-type">{isVariant ? 'Cast variant' : 'Cast'}</span>
                      {tagChips.length > 0 && (
                        <div className="entity-card-tag-strip" style={{ marginTop: 6 }}>
                          {tagChips.map((chip) => (
                            <span
                              key={chip.label}
                              className={`entity-card-tag ${chip.active ? 'is-active' : ''}`.trim()}
                            >
                              {chip.label}
                            </span>
                          ))}
                        </div>
                      )}
                      <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '6px', lineHeight: 1.4 }}>
                        {member.description}
                      </p>
                    </div>
                  )}
                </div>
              );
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
                    className={`entity-card ${hasImage ? 'has-image' : 'no-image'}`.trim()}
                  >
                    <div className="entity-card-image">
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
                <p>No props generated yet.</p>
                <p style={{ fontSize: '13px', marginTop: '8px' }}>
                  Props will be identified during storyboard generation.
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
                      <span>{frame.shotType}:</span>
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
          // A tab is "populated" once its phase has produced enough
          // content for the user to do meaningful work in it. Tabs
          // before the active one stay populated (you can flip back
          // to review what's done); tabs that aren't populated yet
          // mute out so the user is naturally guided to the next
          // step instead of clicking into empty surfaces.
          const populated = isTabPopulated(tab.id, {
            skeletonPlan,
            scriptText,
            cast,
            locations,
            props,
            storyboardFrames,
            timelineFrames,
            finalExport: reports?.finalExport ?? null,
          });
          const isActive = activeTab === tab.id;
          const className = `tab${isActive ? ' active' : ''}${populated ? '' : ' is-muted'}`;
          return (
            <button
              key={tab.id}
              className={className}
              onClick={() => setActiveTab(tab.id)}
              data-populated={populated ? 'true' : 'false'}
              title={populated ? tab.label : `${tab.label} — not populated yet`}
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
