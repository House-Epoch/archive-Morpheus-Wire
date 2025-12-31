'use client';

import { useEffect } from 'react';
import { useParams } from 'next/navigation';
import { useProductionStore } from '@/stores/productionStore';
import { useFrameStore } from '@/stores/frameStore';
import { useAnalysisStore } from '@/stores/analysisStore';
import { Card, CardHeader, CardTitle, CardContent, CardFooter } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { Progress } from '@/components/ui/Progress';
import { FrameGrid } from '@/components/frames/FrameGrid';
import { FrameUploader } from '@/components/frames/FrameUploader';
import { AnalysisPanel } from '@/components/analysis/AnalysisPanel';
import { Play, FileText, Upload, Wand2 } from 'lucide-react';

export default function ProductionDetailPage() {
  const params = useParams();
  const productionId = params.id as string;

  const { currentProduction, selectProduction, parseScript, scenes, isLoading: prodLoading } = useProductionStore();
  const { frames, selectedFrame, selectFrame, fetchFrames, uploadFrames, isLoading: frameLoading } = useFrameStore();
  const { 
    startAnalysis, progress, isAnalyzing, 
    fetchAnalyses, analyses, getAnalysisForFrame,
    generatePrompts, executeBatch, isExecuting 
  } = useAnalysisStore();

  useEffect(() => {
    selectProduction(productionId);
    fetchFrames(productionId);
    fetchAnalyses(productionId);
  }, [productionId, selectProduction, fetchFrames, fetchAnalyses]);

  const handleUpload = async (files: File[]) => {
    await uploadFrames(productionId, files);
  };

  const handleStartAnalysis = () => {
    startAnalysis(productionId);
  };

  const selectedAnalysis = selectedFrame ? getAnalysisForFrame(selectedFrame.id) : undefined;

  // Calculate stats
  const pendingFrames = frames.filter(f => f.status === 'pending').length;
  const analyzedFrames = frames.filter(f => f.status !== 'pending').length;
  const needsEditFrames = frames.filter(f => f.status === 'needs_edit').length;
  const verifiedFrames = frames.filter(f => f.status === 'verified' || f.status === 'approved').length;

  if (!currentProduction) {
    return <div className="animate-pulse">Loading...</div>;
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">{currentProduction.name}</h1>
          <p className="text-gray-500">{currentProduction.description || 'No description'}</p>
        </div>
        <div className="flex gap-3">
          {currentProduction.script_path && (
            <Button variant="outline" onClick={() => parseScript()}>
              <FileText className="w-4 h-4 mr-2" />
              Parse Script
            </Button>
          )}
          <Button 
            onClick={handleStartAnalysis} 
            disabled={frames.length === 0 || isAnalyzing}
            isLoading={isAnalyzing}
          >
            <Play className="w-4 h-4 mr-2" />
            Analyze Frames
          </Button>
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4">
        {[
          { label: 'Total Frames', value: frames.length, color: 'bg-gray-100' },
          { label: 'Pending', value: pendingFrames, color: 'bg-yellow-100' },
          { label: 'Needs Edit', value: needsEditFrames, color: 'bg-orange-100' },
          { label: 'Verified', value: verifiedFrames, color: 'bg-green-100' },
        ].map((stat) => (
          <Card key={stat.label}>
            <CardContent className="p-4">
              <p className="text-sm text-gray-500">{stat.label}</p>
              <p className="text-2xl font-bold">{stat.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Analysis Progress */}
      {isAnalyzing && progress && (
        <Card>
          <CardContent className="py-4">
            <div className="flex items-center justify-between mb-2">
              <span className="font-medium">Analyzing frames...</span>
              <span className="text-sm text-gray-500">
                {progress.completed_frames} / {progress.total_frames}
              </span>
            </div>
            <Progress value={progress.completed_frames} max={progress.total_frames} showLabel />
          </CardContent>
        </Card>
      )}

      {/* Main Content */}
      <div className="grid grid-cols-3 gap-6">
        {/* Left: Frame Grid */}
        <div className="col-span-2 space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center justify-between">
                <span>Frames</span>
                {needsEditFrames > 0 && (
                  <Button 
                    size="sm" 
                    onClick={() => { generatePrompts(productionId); executeBatch(productionId); }}
                    isLoading={isExecuting}
                  >
                    <Wand2 className="w-4 h-4 mr-1" />
                    Fix All ({needsEditFrames})
                  </Button>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <FrameGrid 
                frames={frames} 
                selectedFrame={selectedFrame} 
                onSelectFrame={selectFrame} 
              />
            </CardContent>
            <CardFooter>
              <FrameUploader onUpload={handleUpload} isLoading={frameLoading} />
            </CardFooter>
          </Card>
        </div>

        {/* Right: Analysis Panel */}
        <div>
          {selectedFrame ? (
            <AnalysisPanel frame={selectedFrame} analysis={selectedAnalysis} />
          ) : (
            <Card>
              <CardContent className="py-12 text-center text-gray-500">
                <p>Select a frame to view analysis</p>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

