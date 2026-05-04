import type { OutlineSection } from '../types';

interface OutlineSectionBlocksProps {
  sections?: OutlineSection[];
}

function textValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '';
  }
  if (Array.isArray(value)) {
    return value.map(textValue).filter(Boolean).join(', ');
  }
  if (typeof value === 'object') {
    return '';
  }
  return String(value);
}

function labelFromKey(key: string): string {
  return key
    .replace(/([A-Z])/g, ' $1')
    .replace(/_/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^./, (char) => char.toUpperCase());
}

function renderItem(section: OutlineSection, item: Record<string, unknown>, index: number) {
  const title = textValue(item.name) || textValue(item.title) || textValue(item.sceneId) || `${section.title} ${index + 1}`;
  const bodyKeys = Object.keys(item).filter((key) => {
    const value = item[key];
    return !['id', 'name', 'title', 'sceneId', 'frames', 'variants', 'sublocations', 'directionalViews'].includes(key)
      && textValue(value);
  });
  const frames = Array.isArray(item.frames) ? item.frames as Record<string, unknown>[] : [];
  const variants = Array.isArray(item.variants) ? item.variants as Record<string, unknown>[] : [];
  const sublocations = Array.isArray(item.sublocations) ? item.sublocations as Record<string, unknown>[] : [];

  return (
    <div key={`${section.kind}-${title}-${index}`} className="outline-section-item">
      <div className="outline-section-item-title">{title}</div>
      {bodyKeys.length > 0 && (
        <div className="outline-section-item-fields">
          {bodyKeys.slice(0, 6).map((key) => (
            <div key={key}>
              <span>{labelFromKey(key)}</span>
              <p>{textValue(item[key])}</p>
            </div>
          ))}
        </div>
      )}
      {frames.length > 0 && (
        <div className="outline-section-frame-strip">
          {frames.slice(0, 12).map((frame, frameIndex) => (
            <span key={`${title}-frame-${frameIndex}`}>
              F{textValue(frame.localFrame) || frameIndex + 1}: {textValue(frame.camera) || 'camera'} {textValue(frame.shotTypeTag)}
            </span>
          ))}
        </div>
      )}
      {variants.length > 0 && (
        <div className="outline-section-frame-strip">
          {variants.map((variant, variantIndex) => (
            <span key={`${title}-variant-${variantIndex}`}>{textValue(variant.name) || textValue(variant.stateTag)}</span>
          ))}
        </div>
      )}
      {sublocations.length > 0 && (
        <div className="outline-section-frame-strip">
          {sublocations.map((sub, subIndex) => (
            <span key={`${title}-sub-${subIndex}`}>{textValue(sub.name) || textValue(sub.id)}</span>
          ))}
        </div>
      )}
    </div>
  );
}

export function OutlineSectionBlocks({ sections = [] }: OutlineSectionBlocksProps) {
  const visibleSections = sections.filter((section) => Array.isArray(section.items) && section.items.length > 0);
  if (visibleSections.length === 0) {
    return null;
  }

  return (
    <div className="outline-section-blocks">
      {visibleSections.map((section) => (
        <section key={`${section.kind}-${section.title}`} className="outline-section-block">
          <div className="outline-section-heading">
            <span>{section.title}</span>
            <small>{section.items.length}</small>
          </div>
          <div className="outline-section-items">
            {section.items.slice(0, section.kind === 'beats' ? 20 : 12).map((item, index) => renderItem(section, item, index))}
          </div>
        </section>
      ))}
    </div>
  );
}
