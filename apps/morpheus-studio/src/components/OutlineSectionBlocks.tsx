import type { AgentFocusItem, DialogueBlock, OutlineSection, StoryboardFrame, TimelineFrame } from '../types';
import { fullDialogueForOutlineItem } from '../lib/dialogueDisplay';

interface OutlineSectionBlocksProps {
  sections?: OutlineSection[];
  focusedItemId?: string | null;
  onFocusItem?: (item: AgentFocusItem) => void;
  dialogueBlocks?: DialogueBlock[];
  storyboardFrames?: StoryboardFrame[];
  timelineFrames?: TimelineFrame[];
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

function focusItemFor(section: OutlineSection, item: Record<string, unknown>, index: number): AgentFocusItem {
  const inferredType =
    section.kind === 'locations' ? 'location' :
      section.kind === 'props' ? 'prop' :
        section.kind === 'beats' ? 'outline_frame' :
          section.kind;
  const inferredEditSection =
    inferredType === 'location' ? 'location' :
      inferredType === 'prop' ? 'prop' :
        inferredType === 'cast' ? 'cast' :
          inferredType === 'scene' || inferredType === 'outline_frame' || section.kind === 'summary' ? 'scene_spec' :
            '';
  const id =
    textValue(item.id) ||
    textValue(item.cast_id) ||
    textValue(item.location_id) ||
    textValue(item.prop_id) ||
    textValue(item.sceneId) ||
    `${section.kind}-${index + 1}`;
  const name =
    textValue(item.focusName) ||
    textValue(item.name) ||
    textValue(item.title) ||
    textValue(item.sceneId) ||
    `${section.kind} ${index + 1}`;
  return {
    type: textValue(item.focusType) || inferredType || 'outline',
    id,
    name,
    context: textValue(item.focusContext),
    editSectionType: textValue(item.editSectionType) || inferredEditSection,
    editEntityId: textValue(item.editEntityId) || id,
  };
}

function renderItem(
  section: OutlineSection,
  item: Record<string, unknown>,
  index: number,
  onFocusItem?: (item: AgentFocusItem) => void,
  focusedItemId?: string | null,
  dialogueBlocks?: DialogueBlock[],
  storyboardFrames?: StoryboardFrame[],
  timelineFrames?: TimelineFrame[],
) {
  const focusItem = focusItemFor(section, item, index);
  const title = textValue(item.name) || textValue(item.title) || textValue(item.sceneId) || `${section.kind} ${index + 1}`;
  const showTitle = !['summary', 'beats'].includes(section.kind) && Boolean(title);
  const hiddenKeys = [
    'id',
    'cast_id',
    'location_id',
    'prop_id',
    'name',
    'title',
    'sceneId',
    'frames',
    'variants',
    'sublocations',
    'directionalViews',
    'castVisible',
    'propVisible',
    'dialogueLines',
    'shotDescription',
    'backgroundVisualDescription',
    'sfxDescription',
    'atmosphericSoundDescription',
    'focusName',
    'focusType',
    'focusContext',
    'editSectionType',
    'editEntityId',
  ];
  const bodyKeys = Object.keys(item).filter((key) => {
    const value = item[key];
    if (section.kind === 'summary') {
      return ['entry', 'exit'].includes(key) && textValue(value);
    }
    return !hiddenKeys.includes(key) && textValue(value);
  });
  const frames = Array.isArray(item.frames) ? item.frames as Record<string, unknown>[] : [];
  const variants = Array.isArray(item.variants) ? item.variants as Record<string, unknown>[] : [];
  const sublocations = Array.isArray(item.sublocations) ? item.sublocations as Record<string, unknown>[] : [];
  const cardClassName = [
    'outline-section-item',
    onFocusItem ? 'is-focusable' : '',
    focusedItemId && focusedItemId === focusItem.id ? 'is-focused' : '',
  ].filter(Boolean).join(' ');
  const summaryEntry = textValue(item.entry);
  const summaryExit = textValue(item.exit);
  const beatFrame = textValue(item.localFrame) || String(index + 1);
  const beatScene = textValue(item.sceneNumber);
  const beatShotDescription = textValue(item.shotDescription);
  const beatDescription =
    beatShotDescription ||
    textValue(item.description);
  // Prefer structured dialogueLines; free-text item.dialogue is often a
  // collapsed copy of the first structured line and would double-paint.
  const structuredDialogue = Array.isArray(item.dialogueLines)
    ? (item.dialogueLines as Array<Record<string, unknown>>)
        .map((line) => {
          const speaker = textValue(line.speaker) || textValue(line.character);
          const text =
            textValue(line.line) || textValue(line.text) || textValue(line.dialogue);
          if (!text) return '';
          return [speaker, text].filter(Boolean).join(': ');
        })
        .filter(Boolean)
        // de-dupe speaker:text within the beat card
        .filter((value, index, all) => all.findIndex((other) => other.toLowerCase() === value.toLowerCase()) === index)
        .join(' ')
    : '';
  const beatDialogue =
    structuredDialogue ||
    fullDialogueForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames) ||
    (Array.isArray(item.dialogueLines) && item.dialogueLines.length > 0
      ? ''
      : textValue(item.dialogue));
  const beatShotTypeTag = textValue(item.shotTypeTag);
  const beatShot = beatShotTypeTag && beatShotTypeTag !== beatShotDescription
    ? beatShotTypeTag
    : '';
  const beatInlineText = beatDescription || beatShot;
  const beatLocation = textValue(item.locationId);
  const beatCast = textValue(item.cast);
  const beatBlocking = textValue(item.blocking);

  const content = section.kind === 'summary' ? (
    <div className="outline-summary-card">
      <p>{[summaryEntry, summaryExit].filter(Boolean).join(' ')}</p>
    </div>
  ) : section.kind === 'beats' ? (
    <div className="outline-event-card">
      <div className="outline-event-topline">
        <span>{beatScene ? `B${beatScene}` : 'Beat'}</span>
        <strong>F{beatFrame}</strong>
        {beatInlineText ? <em>{beatInlineText}</em> : null}
      </div>
      {beatDialogue ? <p className="outline-event-dialogue">{beatDialogue}</p> : null}
      <div className="outline-event-meta">
        {beatLocation ? <span>{beatLocation}</span> : null}
        {beatCast ? <span>{beatCast}</span> : null}
      </div>
      {beatBlocking ? <p className="outline-event-blocking">{beatBlocking}</p> : null}
    </div>
  ) : (
    <>
      {showTitle ? <div className="outline-section-item-title">{title}</div> : null}
      {bodyKeys.length > 0 && (
        <div className="outline-section-item-fields">
          {bodyKeys.slice(0, 4).map((key) => (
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
              F{textValue(frame.localFrame) || frameIndex + 1}: {textValue(frame.description) || textValue(frame.shotDescription) || textValue(frame.shotTypeTag)}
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
    </>
  );

  if (onFocusItem) {
    return (
      <button
        key={`${section.kind}-${focusItem.id}-${index}`}
        type="button"
        className={cardClassName}
        data-outline-section={section.kind}
        data-outline-focus-id={focusItem.id}
        data-outline-edit-section={focusItem.editSectionType}
        data-outline-edit-id={focusItem.editEntityId}
        aria-label={`Focus ${focusItem.name} for Morpheus outline edits`}
        title={`Focus ${focusItem.name} for Morpheus outline edits`}
        onClick={() => onFocusItem(focusItem)}
      >
        {content}
      </button>
    );
  }

  return (
    <div key={`${section.kind}-${focusItem.id}-${index}`} className={cardClassName}>
      {content}
    </div>
  );
}

export function OutlineSectionBlocks({
  sections = [],
  focusedItemId = null,
  onFocusItem,
  dialogueBlocks = [],
  storyboardFrames = [],
  timelineFrames = [],
}: OutlineSectionBlocksProps) {
  const visibleSections = sections.filter((section) => Array.isArray(section.items) && section.items.length > 0);
  if (visibleSections.length === 0) {
    return null;
  }

  return (
    <div className="outline-section-blocks">
      {visibleSections.map((section) => (
        <section key={`${section.kind}-${section.title}`} className="outline-section-block" aria-label={section.title}>
          <div className="outline-section-items">
            {section.items
              .slice(0, section.kind === 'beats' ? 160 : 32)
              .map((item, index) =>
                renderItem(
                  section,
                  item,
                  index,
                  onFocusItem,
                  focusedItemId,
                  dialogueBlocks,
                  storyboardFrames,
                  timelineFrames,
                ),
              )}
          </div>
        </section>
      ))}
    </div>
  );
}
