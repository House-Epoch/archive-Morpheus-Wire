import { Box, Clapperboard, Film, Image as ImageIcon, Lightbulb, MapPin, UserRound } from 'lucide-react';
import { useMorpheusStore } from '../store';
import type { AgentMessageAttachment } from '../types';

interface ChatVisualAttachmentsProps {
  attachments?: AgentMessageAttachment[];
}

type FocusType = 'cast' | 'location' | 'prop' | 'scene' | 'frame' | 'storyboard';

interface ResolvedAttachment {
  title: string;
  subtitle?: string;
  imageUrl?: string;
  focusType: FocusType;
}

const TYPE_LABEL: Record<AgentMessageAttachment['type'], string> = {
  frame: 'Frame',
  cast: 'Cast',
  location: 'Location',
  prop: 'Prop',
  scene: 'Scene',
  storyboard: 'Storyboard',
  lighting: 'Lighting',
  blocking: 'Blocking',
};

function AttachmentIcon({ type }: { type: AgentMessageAttachment['type'] }) {
  if (type === 'cast') return <UserRound size={14} />;
  if (type === 'location') return <MapPin size={14} />;
  if (type === 'prop') return <Box size={14} />;
  if (type === 'scene') return <Clapperboard size={14} />;
  if (type === 'lighting') return <Lightbulb size={14} />;
  if (type === 'frame' || type === 'storyboard' || type === 'blocking') return <Film size={14} />;
  return <ImageIcon size={14} />;
}

export function ChatVisualAttachments({ attachments }: ChatVisualAttachmentsProps) {
  const { entities, timelineFrames, storyboardFrames, skeletonPlan, setFocusedItem, setSelectedFrameId } = useMorpheusStore();
  const refs = attachments?.filter((attachment) => attachment.id && attachment.type) ?? [];
  if (!refs.length) return null;

  const resolve = (attachment: AgentMessageAttachment): ResolvedAttachment => {
    if (attachment.type === 'frame' || attachment.type === 'lighting' || attachment.type === 'blocking') {
      const frame = timelineFrames.find((item) => item.id === attachment.id)
        ?? storyboardFrames.find((item) => item.id === attachment.id);
      return {
        title: attachment.type === 'frame' ? frame?.id ?? attachment.id : `${TYPE_LABEL[attachment.type]} ${attachment.id}`,
        subtitle: frame && 'prompt' in frame ? frame.prompt : frame?.description,
        imageUrl: frame?.thumbnailUrl || frame?.imageUrl,
        focusType: 'frame' as const,
      };
    }
    if (attachment.type === 'storyboard') {
      const frame = storyboardFrames.find((item) => item.id === attachment.id);
      return {
        title: frame?.id ?? attachment.id,
        subtitle: frame?.description,
        imageUrl: frame?.thumbnailUrl || frame?.imageUrl,
        focusType: 'storyboard' as const,
      };
    }
    if (attachment.type === 'scene') {
      const scene = skeletonPlan?.scenes.find((item) => item.id === attachment.id);
      return {
        title: scene?.title || scene?.heading || attachment.id,
        subtitle: scene?.location,
        focusType: 'scene' as const,
      };
    }
    const entity = entities.find((item) => item.id === attachment.id && item.type === attachment.type);
    const focusType = attachment.type === 'cast' || attachment.type === 'location' || attachment.type === 'prop'
      ? attachment.type
      : 'frame';
    return {
      title: entity?.name || attachment.id,
      subtitle: entity?.description,
      imageUrl: entity?.thumbnailUrl || entity?.imageUrl,
      focusType,
    };
  };

  return (
    <div className="chat-visual-attachments">
      {refs.map((attachment) => {
        const resolved = resolve(attachment);
        return (
          <button
            key={`${attachment.type}:${attachment.id}`}
            className="chat-visual-card"
            type="button"
            title="Click to navigate · Shift-click to focus the chat on this item"
            onClick={(e) => {
              if (resolved.focusType === 'frame') {
                setSelectedFrameId(attachment.id);
              }
              // Focus is intentionally Shift-click only on desktop, mirroring
              // the convention in DetailPanel + TimelineBar — plain click is
              // navigate / select, Shift-click pins the agent's focus to
              // this item. Mobile uses the long-press pattern instead
              // (see useLongPress wiring in MobileDetailView).
              if (e.shiftKey) {
                setFocusedItem({
                  type: resolved.focusType,
                  id: attachment.id,
                  name: resolved.title,
                });
              }
            }}
          >
            <div className="chat-visual-thumb">
              {resolved.imageUrl ? <img src={resolved.imageUrl} alt="" /> : <AttachmentIcon type={attachment.type} />}
            </div>
            <div className="chat-visual-copy">
              <span>{TYPE_LABEL[attachment.type]}</span>
              <strong>{resolved.title}</strong>
              {resolved.subtitle ? <em>{resolved.subtitle}</em> : null}
            </div>
          </button>
        );
      })}
    </div>
  );
}
