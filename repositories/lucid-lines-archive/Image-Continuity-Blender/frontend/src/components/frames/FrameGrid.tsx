'use client';

import { Frame } from '@/types';
import { framesAPI } from '@/lib/api';
import { cn, getStatusColor } from '@/lib/utils';
import { Badge } from '@/components/ui/Badge';

interface FrameGridProps {
  frames: Frame[];
  selectedFrame: Frame | null;
  onSelectFrame: (frame: Frame) => void;
}

export function FrameGrid({ frames, selectedFrame, onSelectFrame }: FrameGridProps) {
  if (frames.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-gray-500">
        <p>No frames uploaded yet</p>
        <p className="text-sm">Upload frames to get started</p>
      </div>
    );
  }

  // Group frames by scene
  const framesByScene = frames.reduce((acc, frame) => {
    const scene = frame.scene_number;
    if (!acc[scene]) acc[scene] = [];
    acc[scene].push(frame);
    return acc;
  }, {} as Record<number, Frame[]>);

  return (
    <div className="space-y-6">
      {Object.entries(framesByScene).map(([sceneNum, sceneFrames]) => (
        <div key={sceneNum}>
          <h3 className="text-sm font-medium text-gray-700 mb-3">
            Scene {sceneNum}
          </h3>
          <div className="grid grid-cols-4 gap-3">
            {sceneFrames.map((frame) => (
              <button
                key={frame.id}
                onClick={() => onSelectFrame(frame)}
                className={cn(
                  'relative aspect-video rounded-lg overflow-hidden border-2 transition-all',
                  selectedFrame?.id === frame.id
                    ? 'border-primary-500 ring-2 ring-primary-200'
                    : 'border-transparent hover:border-gray-300'
                )}
              >
                <img
                  src={framesAPI.getImageUrl(frame.id)}
                  alt={`Frame ${frame.frame_number}`}
                  className="w-full h-full object-cover"
                />
                <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/70 to-transparent p-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-white font-medium">
                      {frame.frame_number}
                    </span>
                    <Badge
                      variant={
                        frame.status === 'verified' || frame.status === 'approved'
                          ? 'success'
                          : frame.status === 'needs_edit'
                          ? 'warning'
                          : frame.status === 'analyzing' || frame.status === 'editing'
                          ? 'info'
                          : 'default'
                      }
                      className="text-[10px] px-1.5 py-0"
                    >
                      {frame.status}
                    </Badge>
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

