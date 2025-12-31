'use client';

import { Frame, FrameAnalysis } from '@/types';
import { framesAPI } from '@/lib/api';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Progress } from '@/components/ui/Progress';
import { DiscrepancyList } from './DiscrepancyList';
import { useAnalysisStore } from '@/stores/analysisStore';
import { Play, Wand2 } from 'lucide-react';

interface AnalysisPanelProps {
  frame: Frame;
  analysis?: FrameAnalysis;
}

export function AnalysisPanel({ frame, analysis }: AnalysisPanelProps) {
  const { progress, isAnalyzing, isExecuting, generatePrompts, prompts } = useAnalysisStore();

  const framePrompt = prompts.find(p => p.frame_id === frame.id);

  return (
    <div className="space-y-4">
      {/* Frame Preview */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            <span>Frame {frame.frame_number}</span>
            <Badge
              variant={
                frame.status === 'verified' || frame.status === 'approved'
                  ? 'success'
                  : frame.status === 'needs_edit'
                  ? 'warning'
                  : 'default'
              }
            >
              {frame.status}
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <img
            src={framesAPI.getImageUrl(frame.id)}
            alt={`Frame ${frame.frame_number}`}
            className="w-full rounded-lg"
          />
        </CardContent>
      </Card>

      {/* Analysis Progress */}
      {isAnalyzing && progress && (
        <Card>
          <CardContent className="py-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-medium">Analyzing...</span>
              <span className="text-sm text-gray-500">
                {progress.completed_frames} / {progress.total_frames}
              </span>
            </div>
            <Progress
              value={progress.completed_frames}
              max={progress.total_frames}
            />
          </CardContent>
        </Card>
      )}

      {/* Analysis Results */}
      {analysis && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span>Discrepancies ({analysis.discrepancies.length})</span>
              {analysis.discrepancies.length > 0 && !framePrompt && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => generatePrompts(frame.production_id)}
                  isLoading={isExecuting}
                >
                  <Wand2 className="w-4 h-4 mr-1" />
                  Generate Edit
                </Button>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <DiscrepancyList discrepancies={analysis.discrepancies} />
          </CardContent>
        </Card>
      )}

      {/* Edit Prompt */}
      {framePrompt && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span>Edit Prompt</span>
              <Badge
                variant={
                  framePrompt.status === 'completed' || framePrompt.status === 'verified'
                    ? 'success'
                    : framePrompt.status === 'failed'
                    ? 'error'
                    : 'info'
                }
              >
                {framePrompt.status}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {framePrompt.instructions.map((inst, idx) => (
                <div key={idx} className="flex items-center gap-2 text-sm">
                  <span className="text-gray-500">[{inst.entity_id}]</span>
                  <span className="font-mono bg-gray-100 px-2 py-1 rounded">
                    {inst.arrow_notation}
                  </span>
                </div>
              ))}
            </div>
            {framePrompt.status === 'pending' && (
              <Button className="w-full mt-4" isLoading={isExecuting}>
                <Play className="w-4 h-4 mr-2" />
                Execute Edit
              </Button>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

