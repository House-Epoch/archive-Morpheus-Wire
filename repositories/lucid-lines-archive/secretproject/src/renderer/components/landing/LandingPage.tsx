import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card } from '../shared/Card';
import { Modal } from '../shared/Modal';
import { Button } from '../shared/Button';
import { LoadingSpinner } from '../shared/LoadingSpinner';
import type { ProjectMeta } from '../../types/electron';
import { api } from '../../ipc/renderer-api';

interface PipelineProgress {
  stage: string;
  stageIndex: number;
  totalStages: number;
  message: string;
  percent: number;
}

export function LandingPage() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState<ProjectMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [showNewProject, setShowNewProject] = useState(false);
  const [newName, setNewName] = useState('');
  const [newScope, setNewScope] = useState('series');
  const [pitchIdea, setPitchIdea] = useState('');
  const [scriptPath, setScriptPath] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [pipelineRunning, setPipelineRunning] = useState(false);
  const [progress, setProgress] = useState<PipelineProgress | null>(null);

  useEffect(() => {
    api.project.list().then((list: ProjectMeta[]) => {
      setProjects(list ?? []);
      setLoading(false);
    });
  }, []);

  // Pipeline progress listener
  useEffect(() => {
    const unsub = api.on('engine:progress', (data: unknown) => {
      setProgress(data as PipelineProgress);
    });
    return unsub;
  }, []);

  const handleUpload = async () => {
    const paths = await api.files.openFileDialog([
      { name: 'Scripts', extensions: ['md', 'txt', 'pdf'] },
    ]);
    if (paths && paths.length > 0) {
      setScriptPath(paths[0]);
    }
  };

  const handleCreate = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    const result = await api.project.create({
      name: newName,
      scope: newScope,
      pitchIdea: pitchIdea || undefined,
    });

    if (scriptPath) {
      // Run full ingestion pipeline
      setPipelineRunning(true);
      setProgress({ stage: 'init', stageIndex: 0, totalStages: 8, message: 'Starting pipeline...', percent: 0 });

      try {
        await api.engine.runPipeline(scriptPath);
      } catch {
        // Pipeline may fail but project is still created
      }

      setPipelineRunning(false);
      setProgress(null);
    }

    setCreating(false);
    setShowNewProject(false);
    setNewName('');
    setPitchIdea('');
    setScriptPath(null);
    navigate(`/project/${result.id}/world/home`);
  };

  return (
    <div className="h-full overflow-y-auto p-6">
      {/* Library */}
      <section className="mb-8">
        <h2 className="text-xl font-bold text-text-primary mb-4">Library</h2>
        {loading ? (
          <LoadingSpinner message="Loading projects..." />
        ) : projects.length === 0 ? (
          <div className="text-center py-16">
            <p className="text-text-muted mb-4">No projects yet. Create your first story.</p>
            <Button onClick={() => setShowNewProject(true)}>+ New Project</Button>
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
            {projects.map((p) => (
              <Card
                key={p.id}
                hover
                onClick={() => navigate(`/project/${p.id}/world/home`)}
                className="aspect-[2/3] flex flex-col items-center justify-center"
              >
                <div className="w-full aspect-[2/3] bg-bg-tertiary rounded-lg mb-3 flex items-center justify-center">
                  <span className="text-3xl text-text-muted">&#9881;</span>
                </div>
                <p className="text-sm font-medium text-text-primary text-center truncate w-full">{p.name}</p>
              </Card>
            ))}
          </div>
        )}
      </section>

      {/* Recent */}
      <section>
        <h2 className="text-xl font-bold text-text-primary mb-4">Recent</h2>
        <div className="flex gap-3 overflow-x-auto pb-2">
          {projects.slice(0, 8).map((p) => (
            <Card
              key={p.id}
              hover
              onClick={() => navigate(`/project/${p.id}/world/home`)}
              className="shrink-0 w-28"
            >
              <div className="w-full aspect-square bg-bg-tertiary rounded-lg mb-2 flex items-center justify-center">
                <span className="text-xl text-text-muted">&#9881;</span>
              </div>
              <p className="text-xs text-text-secondary text-center truncate">{p.name}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* New Project Modal */}
      <Modal open={showNewProject} onClose={() => !pipelineRunning && setShowNewProject(false)} title="New Project">
        <div className="flex flex-col gap-4">
          <div>
            <label className="block text-sm text-text-secondary mb-1">Project Name</label>
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="The Orchids Gambit"
              className="w-full px-3 py-2 bg-bg-primary border border-border rounded-lg text-text-primary text-sm focus:border-accent focus:outline-none"
              autoFocus
              disabled={pipelineRunning}
            />
          </div>
          <div>
            <label className="block text-sm text-text-secondary mb-1">Scope</label>
            <select
              value={newScope}
              onChange={(e) => setNewScope(e.target.value)}
              className="w-full px-3 py-2 bg-bg-primary border border-border rounded-lg text-text-primary text-sm focus:border-accent focus:outline-none"
              disabled={pipelineRunning}
            >
              <option value="series">Series</option>
              <option value="feature">Feature Film</option>
              <option value="short">Short Film</option>
              <option value="book">Book</option>
              <option value="comic">Comic</option>
            </select>
          </div>
          <div>
            <label className="block text-sm text-text-secondary mb-1">Pitch Idea</label>
            <textarea
              value={pitchIdea}
              onChange={(e) => setPitchIdea(e.target.value)}
              placeholder="Type your idea and story starting point here..."
              className="w-full px-3 py-2 bg-bg-primary border border-border rounded-lg text-text-primary text-sm focus:border-accent focus:outline-none resize-none h-28"
              disabled={pipelineRunning}
            />
          </div>
          <div>
            <Button
              variant="secondary"
              size="sm"
              onClick={handleUpload}
              disabled={pipelineRunning}
            >
              {scriptPath ? `\u2713 ${scriptPath.split(/[\\/]/).pop()}` : '\uD83D\uDCCE Upload Script'}
            </Button>
            {scriptPath && (
              <span className="ml-2 text-xs text-text-muted">
                Script will be processed after creation
              </span>
            )}
          </div>

          {/* Pipeline progress */}
          {pipelineRunning && progress && (
            <div className="border border-accent/20 rounded-lg p-3 bg-accent/5">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-4 h-4 border-2 border-accent/30 border-t-accent rounded-full animate-spin" />
                <span className="text-xs font-medium text-accent">{progress.message}</span>
              </div>
              <div className="w-full bg-bg-tertiary rounded-full h-1.5">
                <div
                  className="bg-accent h-1.5 rounded-full transition-all duration-500"
                  style={{ width: `${progress.percent}%` }}
                />
              </div>
              <p className="text-[10px] text-text-muted mt-1">
                Stage {progress.stageIndex + 1} of {progress.totalStages}
              </p>
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <Button variant="ghost" onClick={() => setShowNewProject(false)} disabled={pipelineRunning}>
              Cancel
            </Button>
            <Button onClick={handleCreate} disabled={!newName.trim() || creating || pipelineRunning}>
              {pipelineRunning ? 'Processing...' : creating ? 'Creating...' : scriptPath ? 'Create & Process' : 'Create'}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
