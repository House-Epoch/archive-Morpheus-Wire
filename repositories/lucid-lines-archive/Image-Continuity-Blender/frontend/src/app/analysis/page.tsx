'use client';

import { useEffect } from 'react';
import { useProductionStore } from '@/stores/productionStore';
import { useFrameStore } from '@/stores/frameStore';
import { useAnalysisStore } from '@/stores/analysisStore';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { Progress } from '@/components/ui/Progress';
import { DiscrepancyList } from '@/components/analysis/DiscrepancyList';
import { Search, Play, ChevronDown, AlertTriangle } from 'lucide-react';

export default function AnalysisPage() {
  const { productions, fetchProductions, currentProduction, selectProduction } = useProductionStore();
  const { frames, fetchFrames } = useFrameStore();
  const { 
    analyses, fetchAnalyses, 
    startAnalysis, progress, isAnalyzing 
  } = useAnalysisStore();

  useEffect(() => {
    fetchProductions();
  }, [fetchProductions]);

  useEffect(() => {
    if (currentProduction) {
      fetchFrames(currentProduction.id);
      fetchAnalyses(currentProduction.id);
    }
  }, [currentProduction, fetchFrames, fetchAnalyses]);

  const handleProductionChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const prodId = e.target.value;
    if (prodId) selectProduction(prodId);
  };

  const handleStartAnalysis = () => {
    if (currentProduction) {
      startAnalysis(currentProduction.id);
    }
  };

  // Aggregate all discrepancies
  const allDiscrepancies = analyses.flatMap(a => a.discrepancies);
  const criticalCount = allDiscrepancies.filter(d => d.severity === 'critical' || d.severity === 'high').length;
  const mediumCount = allDiscrepancies.filter(d => d.severity === 'medium').length;
  const lowCount = allDiscrepancies.filter(d => d.severity === 'low').length;

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Analysis</h1>
          <p className="text-gray-500">Dual-model continuity analysis</p>
        </div>
        <div className="flex items-center gap-4">
          <div className="relative">
            <select
              value={currentProduction?.id || ''}
              onChange={handleProductionChange}
              className="appearance-none bg-white border border-gray-300 rounded-lg px-4 py-2 pr-10 focus:ring-2 focus:ring-primary-500"
            >
              <option value="">Select Production</option>
              {productions.map((prod) => (
                <option key={prod.id} value={prod.id}>{prod.name}</option>
              ))}
            </select>
            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
          </div>
          <Button 
            onClick={handleStartAnalysis}
            disabled={!currentProduction || frames.length === 0 || isAnalyzing}
            isLoading={isAnalyzing}
          >
            <Play className="w-4 h-4 mr-2" />
            Start Analysis
          </Button>
        </div>
      </div>

      {/* Progress */}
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
            {progress.current_frame_id && (
              <p className="text-sm text-gray-500 mt-2">Current: {progress.current_frame_id}</p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Summary Stats */}
      {analyses.length > 0 && (
        <div className="grid grid-cols-4 gap-4">
          <Card>
            <CardContent className="p-4">
              <p className="text-sm text-gray-500">Frames Analyzed</p>
              <p className="text-2xl font-bold">{analyses.length}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-sm text-gray-500">Total Discrepancies</p>
              <p className="text-2xl font-bold">{allDiscrepancies.length}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4 flex items-center gap-3">
              <AlertTriangle className="w-8 h-8 text-red-500" />
              <div>
                <p className="text-sm text-gray-500">Critical/High</p>
                <p className="text-2xl font-bold text-red-600">{criticalCount}</p>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-sm text-gray-500">Medium / Low</p>
              <p className="text-2xl font-bold">{mediumCount} / {lowCount}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Discrepancy List */}
      {!currentProduction ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Search className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">Select a Production</h3>
            <p className="text-gray-500">Choose a production to view analysis results</p>
          </CardContent>
        </Card>
      ) : allDiscrepancies.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Search className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">No Analysis Results</h3>
            <p className="text-gray-500 mb-4">Run analysis to detect continuity issues</p>
            <Button onClick={handleStartAnalysis} disabled={frames.length === 0}>
              <Play className="w-4 h-4 mr-2" />
              Start Analysis
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>All Discrepancies</CardTitle>
          </CardHeader>
          <CardContent>
            <DiscrepancyList discrepancies={allDiscrepancies} />
          </CardContent>
        </Card>
      )}
    </div>
  );
}

