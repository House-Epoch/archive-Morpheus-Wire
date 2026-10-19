'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useProductionStore } from '@/stores/productionStore';
import { useReferenceStore } from '@/stores/referenceStore';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { ReferenceCard } from '@/components/references/ReferenceCard';
import { Users, Upload, X, FolderOpen } from 'lucide-react';

export default function ReferencesPage() {
  const { productions, fetchProductions } = useProductionStore();
  const { references, fetchReferences, uploadReference, isLoading, currentProjectId } = useReferenceStore();
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [showUploader, setShowUploader] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [extractAttrs, setExtractAttrs] = useState(true);
  const [filter, setFilter] = useState<string>('all');

  useEffect(() => {
    fetchProductions();
  }, [fetchProductions]);

  useEffect(() => {
    if (selectedProjectId) {
      fetchReferences(selectedProjectId);
    }
  }, [selectedProjectId, fetchReferences]);

  const handleUpload = async () => {
    if (!file || !selectedProjectId) return;
    try {
      await uploadReference(selectedProjectId, file, extractAttrs);
      setFile(null);
      setShowUploader(false);
    } catch (err) {
      // Error handled by store
    }
  };

  const filteredRefs = filter === 'all' 
    ? references 
    : references.filter(r => r.entity_type === filter);

  const entityTypes = ['all', ...new Set(references.map(r => r.entity_type))];

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Reference Sheets</h1>
          <p className="text-gray-500">Character and prop reference images</p>
        </div>
        <Button onClick={() => setShowUploader(true)} disabled={!selectedProjectId}>
          <Upload className="w-4 h-4 mr-2" />
          Upload Reference
        </Button>
      </div>

      {/* Project Selector */}
      <Card>
        <CardContent className="py-4">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            <FolderOpen className="w-4 h-4 inline mr-1" />
            Select Project
          </label>
          <select
            value={selectedProjectId || ''}
            onChange={(e) => setSelectedProjectId(e.target.value || null)}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          >
            <option value="">-- Select a project --</option>
            {productions.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </CardContent>
      </Card>

      {/* Filter Tabs */}
      {selectedProjectId && (
        <div className="flex gap-2">
          {entityTypes.map((type) => (
            <button
              key={type}
              onClick={() => setFilter(type)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                filter === type
                  ? 'bg-primary-100 text-primary-700'
                  : 'text-gray-600 hover:bg-gray-100'
              }`}
            >
              {type.charAt(0).toUpperCase() + type.slice(1)}
            </button>
          ))}
        </div>
      )}

      {/* Upload Modal */}
      {showUploader && (
        <Card className="animate-slide-up">
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span>Upload Reference Sheet</span>
              <button onClick={() => setShowUploader(false)} className="text-gray-400 hover:text-gray-600">
                <X className="w-5 h-5" />
              </button>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Reference Image
                </label>
                <label className="flex items-center justify-center px-6 py-8 border-2 border-dashed border-gray-300 rounded-lg cursor-pointer hover:border-gray-400">
                  <div className="text-center">
                    <Upload className="w-8 h-8 mx-auto text-gray-400 mb-2" />
                    <span className="text-gray-600">
                      {file ? file.name : 'Click to select image'}
                    </span>
                    <p className="text-xs text-gray-500 mt-1">
                      Filename format: entity_id.png (e.g., char_alice.png)
                    </p>
                  </div>
                  <input
                    type="file"
                    accept="image/png,image/jpeg"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                    className="hidden"
                  />
                </label>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id="extractAttrs"
                  checked={extractAttrs}
                  onChange={(e) => setExtractAttrs(e.target.checked)}
                  className="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                />
                <label htmlFor="extractAttrs" className="text-sm text-gray-700">
                  Extract attributes using AI
                </label>
              </div>
              <div className="flex justify-end gap-3">
                <Button variant="ghost" onClick={() => setShowUploader(false)}>
                  Cancel
                </Button>
                <Button onClick={handleUpload} disabled={!file} isLoading={isLoading}>
                  Upload
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* References Grid */}
      {!selectedProjectId ? (
        <Card>
          <CardContent className="py-12 text-center">
            <FolderOpen className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">Select a Project</h3>
            <p className="text-gray-500 mb-4">Choose a project above to view its reference sheets</p>
          </CardContent>
        </Card>
      ) : filteredRefs.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Users className="w-16 h-16 mx-auto mb-4 text-gray-300" />
            <h3 className="text-lg font-medium text-gray-900 mb-2">No References Yet</h3>
            <p className="text-gray-500 mb-4">Upload reference sheets for characters and props</p>
            <Button onClick={() => setShowUploader(true)}>
              <Upload className="w-4 h-4 mr-2" />
              Upload Reference
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-4 gap-6">
          {filteredRefs.map((ref) => (
            <ReferenceCard key={ref.id} reference={ref} />
          ))}
        </div>
      )}
    </div>
  );
}

