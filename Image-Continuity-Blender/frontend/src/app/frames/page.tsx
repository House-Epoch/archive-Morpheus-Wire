'use client';

import { useEffect, useState } from 'react';
import { useProductionStore } from '@/stores/productionStore';
import { useFrameStore } from '@/stores/frameStore';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { FrameGrid } from '@/components/frames/FrameGrid';
import { FrameUploader } from '@/components/frames/FrameUploader';
import { Image, ChevronDown } from 'lucide-react';

export default function FramesPage() {
  const { productions, fetchProductions, currentProduction, selectProduction } = useProductionStore();
  const { frames, selectedFrame, selectFrame, fetchFrames, uploadFrames, isLoading } = useFrameStore();
  const [showUploader, setShowUploader] = useState(false);

  useEffect(() => {
    fetchProductions();
  }, [fetchProductions]);

  useEffect(() => {
    if (currentProduction) {
      fetchFrames(currentProduction.id);
    }
  }, [currentProduction, fetchFrames]);

  const handleProductionChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const prodId = e.target.value;
    if (prodId) {
      selectProduction(prodId);
    }
  };

  const handleUpload = async (files: File[]) => {
    if (!currentProduction) return;
    await uploadFrames(currentProduction.id, files);
    setShowUploader(false);
  };

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Frames</h1>
          <p className="text-gray-500">Manage production frames</p>
        </div>
        <div className="flex items-center gap-4">
          {/* Production Selector */}
          <div className="relative">
            <select
              value={currentProduction?.id || ''}
              onChange={handleProductionChange}
              className="appearance-none bg-white border border-gray-300 rounded-lg px-4 py-2 pr-10 focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
            >
              <option value="">Select Production</option>
              {productions.map((prod) => (
                <option key={prod.id} value={prod.id}>
                  {prod.name}
                </option>
              ))}
            </select>
            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
          </div>
          
          <Button 
            onClick={() => setShowUploader(!showUploader)}
            disabled={!currentProduction}
          >
            <Image className="w-4 h-4 mr-2" />
            Upload Frames
          </Button>
        </div>
      </div>

      {/* Uploader */}
      {showUploader && currentProduction && (
        <Card className="animate-slide-up">
          <CardHeader>
            <CardTitle>Upload Frames</CardTitle>
          </CardHeader>
          <CardContent>
            <FrameUploader onUpload={handleUpload} isLoading={isLoading} />
          </CardContent>
        </Card>
      )}

      {/* Frame Grid */}
      {!currentProduction ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Image className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">Select a Production</h3>
            <p className="text-gray-500">Choose a production to view and manage its frames</p>
          </CardContent>
        </Card>
      ) : frames.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Image className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">No Frames Yet</h3>
            <p className="text-gray-500 mb-4">Upload frames to get started</p>
            <Button onClick={() => setShowUploader(true)}>
              Upload Frames
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>
              {currentProduction.name} - {frames.length} Frames
            </CardTitle>
          </CardHeader>
          <CardContent>
            <FrameGrid
              frames={frames}
              selectedFrame={selectedFrame}
              onSelectFrame={selectFrame}
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}

