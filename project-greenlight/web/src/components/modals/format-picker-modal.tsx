'use client';

import { useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import * as VisuallyHidden from '@radix-ui/react-visually-hidden';
import { X, BookOpen, Video, Image as ImageIcon, ArrowRight } from 'lucide-react';
import { useStore } from '@/lib/store';
import { fetchAPI } from '@/lib/utils';
import { cn } from '@/lib/utils';

interface FormatPickerModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onFormatSelected?: (format: string) => void;
}

const formats = [
  {
    id: 'comic' as const,
    label: 'Comic',
    icon: BookOpen,
    description: '3:4 aspect ratio. Page/panel/beat structure for graphic novels and webtoons.',
    color: 'from-orange-600 to-red-600',
    borderColor: 'border-orange-500/50',
    bgColor: 'bg-orange-500/10',
  },
  {
    id: 'video' as const,
    label: 'Video',
    icon: Video,
    description: 'Scene-based structure with 4 modalities: image, motion, audio, music.',
    color: 'from-blue-600 to-indigo-600',
    borderColor: 'border-blue-500/50',
    bgColor: 'bg-blue-500/10',
  },
  {
    id: 'storyboard' as const,
    label: 'Storyboard',
    icon: ImageIcon,
    description: 'Frame-based layout for pre-production visualization and shot planning.',
    color: 'from-green-600 to-teal-600',
    borderColor: 'border-green-500/50',
    bgColor: 'bg-green-500/10',
  },
];

export function FormatPickerModal({ open, onOpenChange, onFormatSelected }: FormatPickerModalProps) {
  const { currentProject, setProductionRunId, setProductionFormat, setWorkspaceMode } = useStore();
  const [selected, setSelected] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConfirm = async () => {
    if (!selected || !currentProject) return;
    // Prevent concurrent run creation if one was already restored while the modal was open
    if (useStore.getState().productionRunId) {
      onOpenChange(false);
      return;
    }
    setIsSubmitting(true);
    setError(null);

    try {
      const result = await fetchAPI<{ run_id: string; status: string }>(
        `/api/projects/${currentProject.id}/produce`,
        {
          method: 'POST',
          body: JSON.stringify({ format: selected }),
        },
      );

      // Store the run_id and format for status polling
      setProductionRunId(result.run_id);
      setProductionFormat(selected);
      setWorkspaceMode('produce');

      onOpenChange(false);
      onFormatSelected?.(selected);
      setSelected(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to start production');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50" />
        <Dialog.Content className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-full max-w-lg max-w-[calc(100vw-2rem)] max-h-[calc(100vh-2rem)] overflow-y-auto bg-card border border-border rounded-xl shadow-2xl z-50 p-6">
          <VisuallyHidden.Root>
            <Dialog.Title>Choose Output Format</Dialog.Title>
          </VisuallyHidden.Root>

          <div className="flex items-center justify-between mb-6">
            <h2 className="text-lg font-semibold">Choose Output Format</h2>
            <Dialog.Close asChild>
              <button className="p-1.5 hover:bg-secondary rounded">
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          <p className="text-sm text-muted-foreground mb-4">
            Select how your project should be produced. This determines the structure and deliverables.
          </p>

          <div className="space-y-3 mb-6">
            {formats.map((format) => {
              const Icon = format.icon;
              const isSelected = selected === format.id;
              return (
                <button
                  key={format.id}
                  onClick={() => setSelected(format.id)}
                  className={cn(
                    "w-full flex items-start gap-4 p-4 rounded-lg border-2 transition-all text-left",
                    isSelected
                      ? `${format.borderColor} ${format.bgColor} ring-1 ring-primary/20`
                      : "border-border hover:border-muted-foreground/30 hover:bg-secondary/50"
                  )}
                >
                  <div className={cn(
                    "p-2.5 rounded-lg bg-gradient-to-br text-white shrink-0",
                    format.color
                  )}>
                    <Icon className="h-5 w-5" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium">{format.label}</div>
                    <p className="text-sm text-muted-foreground mt-0.5">
                      {format.description}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>

          {error && (
            <div className="mb-4 p-3 bg-destructive/10 border border-destructive/30 rounded-lg text-sm text-destructive">
              {error}
            </div>
          )}

          <div className="flex gap-3">
            <Dialog.Close asChild>
              <button className="flex-1 px-4 py-2.5 bg-secondary rounded-lg hover:bg-secondary/80 transition-colors text-sm font-medium">
                Cancel
              </button>
            </Dialog.Close>
            <button
              onClick={handleConfirm}
              disabled={!selected || isSubmitting}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors disabled:opacity-50 text-sm font-medium"
            >
              {isSubmitting ? 'Starting...' : 'Start Production'}
              {!isSubmitting && <ArrowRight className="h-4 w-4" />}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
