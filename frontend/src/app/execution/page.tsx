'use client';

import { useEffect } from 'react';
import { useProductionStore } from '@/stores/productionStore';
import { useAnalysisStore } from '@/stores/analysisStore';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { Wand2, Play, ChevronDown, Check, Clock, AlertCircle } from 'lucide-react';

export default function ExecutionPage() {
  const { productions, fetchProductions, currentProduction, selectProduction } = useProductionStore();
  const { 
    prompts, fetchPrompts, generatePrompts, 
    executePrompt, executeBatch, isExecuting 
  } = useAnalysisStore();

  useEffect(() => {
    fetchProductions();
  }, [fetchProductions]);

  useEffect(() => {
    if (currentProduction) {
      fetchPrompts(currentProduction.id);
    }
  }, [currentProduction, fetchPrompts]);

  const handleProductionChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const prodId = e.target.value;
    if (prodId) selectProduction(prodId);
  };

  const handleGeneratePrompts = () => {
    if (currentProduction) {
      generatePrompts(currentProduction.id);
    }
  };

  const handleExecuteAll = () => {
    if (currentProduction) {
      executeBatch(currentProduction.id);
    }
  };

  const pendingPrompts = prompts.filter(p => p.status === 'pending');
  const completedPrompts = prompts.filter(p => p.status === 'completed' || p.status === 'verified');
  const failedPrompts = prompts.filter(p => p.status === 'failed');

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed':
      case 'verified':
        return <Check className="w-4 h-4 text-green-500" />;
      case 'pending':
      case 'queued':
        return <Clock className="w-4 h-4 text-yellow-500" />;
      case 'failed':
        return <AlertCircle className="w-4 h-4 text-red-500" />;
      default:
        return null;
    }
  };

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Execution</h1>
          <p className="text-gray-500">Single-pass image editing</p>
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
          <Button variant="outline" onClick={handleGeneratePrompts} disabled={!currentProduction} isLoading={isExecuting}>
            <Wand2 className="w-4 h-4 mr-2" />
            Generate Prompts
          </Button>
          <Button onClick={handleExecuteAll} disabled={pendingPrompts.length === 0} isLoading={isExecuting}>
            <Play className="w-4 h-4 mr-2" />
            Execute All ({pendingPrompts.length})
          </Button>
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-gray-500">Total Prompts</p>
            <p className="text-2xl font-bold">{prompts.length}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-gray-500">Pending</p>
            <p className="text-2xl font-bold text-yellow-600">{pendingPrompts.length}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-gray-500">Completed</p>
            <p className="text-2xl font-bold text-green-600">{completedPrompts.length}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-gray-500">Failed</p>
            <p className="text-2xl font-bold text-red-600">{failedPrompts.length}</p>
          </CardContent>
        </Card>
      </div>

      {/* Prompts List */}
      {!currentProduction ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Wand2 className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">Select a Production</h3>
            <p className="text-gray-500">Choose a production to view edit prompts</p>
          </CardContent>
        </Card>
      ) : prompts.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Wand2 className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">No Edit Prompts</h3>
            <p className="text-gray-500 mb-4">Generate prompts from analysis results</p>
            <Button onClick={handleGeneratePrompts}>
              <Wand2 className="w-4 h-4 mr-2" />
              Generate Prompts
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Edit Prompts</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {prompts.map((prompt) => (
                <div key={prompt.id} className="flex items-center justify-between p-4 border border-gray-200 rounded-lg hover:border-gray-300">
                  <div className="flex items-center gap-3">
                    {getStatusIcon(prompt.status)}
                    <div>
                      <p className="font-medium">Frame: {prompt.frame_id.slice(0, 8)}...</p>
                      <p className="text-sm text-gray-500">
                        {prompt.instructions.length} instruction(s)
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <Badge variant={
                      prompt.status === 'completed' || prompt.status === 'verified' ? 'success' :
                      prompt.status === 'failed' ? 'error' : 'warning'
                    }>
                      {prompt.status}
                    </Badge>
                    {prompt.status === 'pending' && (
                      <Button size="sm" onClick={() => executePrompt(prompt.id)} isLoading={isExecuting}>
                        Execute
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

