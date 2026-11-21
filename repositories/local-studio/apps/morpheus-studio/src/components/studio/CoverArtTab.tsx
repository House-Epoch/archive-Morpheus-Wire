import { useEffect, useRef, useState, type DragEvent } from 'react';
import { ImagePlus, Sparkles } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import type { StudioView } from '../../types';
import { announceStageRun, useStageRun } from '../../lib/stageRun';
import { CoverStandIn } from './CoverStandIn';
import { COVER_MODEL_NAMES, coverRoute, coverRouteLine, coverSourceLine } from './coverArt';
import './coverArt.css';

const MAX_UPLOAD_BYTES = 256 * 1024 * 1024;

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '');
    reader.readAsDataURL(file);
  });
}

const message = (error: unknown, fallback: string) => (error instanceof Error && error.message ? error.message : fallback);
// The workspace reads the project again whenever this fires.
const reread = () => window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));

/**
 * Media → Cover art: the project's 2:3 cover. Upload one, pick an earlier one, or prompt a render;
 * until there is one, the shelf's stand-in shows here too.
 */
export function CoverArtTab({ studio }: { studio: StudioView }) {
  const api = window.electronAPI;
  const project = useMorpheusStore((s) => s.currentProject);
  const projectDir = project?.localPath ?? null;
  const running = useStageRun();
  const cover = studio.brief.cover ?? null;
  const url = cover?.url ?? studio.brief.coverUrl ?? null;
  const [prompt, setPrompt] = useState('');
  const [useStory, setUseStory] = useState(true);
  const [busy, setBusy] = useState<null | 'upload' | 'choose' | 'render'>(null);
  const [progress, setProgress] = useState<{ percent: number; text: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dropping, setDropping] = useState(false);
  const [broken, setBroken] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  const canUseStory = Boolean(cover?.styleReference);
  const route = coverRoute(cover, useStory && canUseStory);
  const disabled = Boolean(busy) || Boolean(running) || !projectDir || !api;

  useEffect(() => {
    if (busy !== 'render' || !api?.onPipelineProgress) return;
    return api.onPipelineProgress((p) => setProgress({ percent: Math.max(4, Math.min(100, Number(p.percent) || 0)), text: p.message || '' }));
  }, [busy, api]);

  const upload = async (file: File | undefined) => {
    if (!file || !projectDir || !api || disabled) return;
    if (!file.type.startsWith('image/')) { setError('Choose an image file (PNG, JPG or WebP).'); return; }
    if (file.size > MAX_UPLOAD_BYTES) { setError('That image is larger than 256 MB.'); return; }
    setBusy('upload'); setError(null);
    try {
      const sent = await api.chatUpload(projectDir, [{ name: file.name, data: await readAsBase64(file) }]);
      const path = sent?.attachments?.[0]?.path;
      if (!sent?.ok || !path) throw new Error(sent?.error || 'The image could not be added to the project.');
      const set = await api.chatSetCover(projectDir, path);
      if (!set?.ok) throw new Error(set?.error || 'The cover could not be saved.');
      await api.chatRecord(projectDir, `New cover art: the creator's image (${file.name}).`).catch(() => undefined);
      reread();
    } catch (e) {
      setError(message(e, 'The cover could not be saved.'));
    } finally {
      setBusy(null);
    }
  };

  const choose = async (path: string) => {
    if (!projectDir || !api || disabled || path === cover?.path) return;
    setBusy('choose'); setError(null);
    try {
      const set = await api.chatSetCover(projectDir, path);
      if (!set?.ok) throw new Error(set?.error || 'That cover could not be used.');
      reread();
    } catch (e) {
      setError(message(e, 'That cover could not be used.'));
    } finally {
      setBusy(null);
    }
  };

  const render = async () => {
    if (!projectDir || !api || disabled) return;
    setBusy('render'); setError(null); setProgress({ percent: 4, text: 'Starting…' });
    announceStageRun({ active: true, stage: 'cover' });
    try {
      const saved = await api.chatCoverRequest(projectDir, { prompt: prompt.trim(), useIngredients: useStory && canUseStory });
      if (!saved?.ok) throw new Error(saved?.error || 'The cover request could not be saved.');
      const result = await api.runStage({ projectDir, stage: 'cover', authorized: true });
      if (!result?.ok) throw new Error(result?.cancelled ? 'The cover render was stopped.' : 'The cover did not render.');
      const model = (result as { model?: string }).model ?? saved.plan?.model ?? route.model;
      await api.chatRecord(projectDir, `Cover art rendered with ${COVER_MODEL_NAMES[model] ?? model}${prompt.trim() ? ` from the creator's prompt: "${prompt.trim().slice(0, 300)}"` : ''}.`, 'activity', 'cover').catch(() => undefined);
      setPrompt('');
    } catch (e) {
      const text = message(e, 'The cover did not render.');
      setError(text);
      await api.chatRecord(projectDir, `Cover art stopped: ${text}`, 'error', 'cover').catch(() => undefined);
    } finally {
      announceStageRun({ active: false, stage: 'cover' });
      setBusy(null); setProgress(null);
    }
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault(); setDropping(false);
    void upload(Array.from(e.dataTransfer.files).find((f) => f.type.startsWith('image/')));
  };

  const source = coverSourceLine(cover);
  const showImage = url && broken !== url;
  return (
    <div className="sc-cover" data-testid="cover-art-tab">
      <div className={`sc-cover-frame${dropping ? ' is-dropping' : ''}`} data-testid="cover-art-frame"
        onDragOver={(e) => { if (!disabled) { e.preventDefault(); setDropping(true); } }} onDragLeave={() => setDropping(false)} onDrop={onDrop}>
        {showImage
          ? <img src={url} alt={`Cover art for ${studio.brief.name}`} onError={() => setBroken(url)} data-testid="cover-art-image" />
          : <CoverStandIn seed={project?.id ?? studio.brief.name} title={studio.brief.name} />}
        <span className={`sc-badge${cover?.source === 'upload' ? ' is-yours' : ''}`}>{showImage ? 'Cover art' : 'Stand-in'}</span>
        {busy === 'render' && progress ? (
          <div className="sc-cover-busy" role="status" data-testid="cover-art-progress">
            <Sparkles size={18} aria-hidden="true" />
            <span>{progress.text || 'Rendering the cover…'}</span>
            <span className="sc-cover-bar" aria-hidden="true"><span style={{ width: `${progress.percent}%` }} /></span>
          </div>
        ) : null}
      </div>

      <div className="sc-cover-side">
        <div className="sc-group">
          <h2>Cover art</h2>
          <p className="sc-cover-source" data-testid="cover-art-source">
            {showImage
              ? <>{source || 'Cover art'}{cover?.prompt ? <span className="sc-faint">· “{cover.prompt.slice(0, 120)}{cover.prompt.length > 120 ? '…' : ''}”</span> : null}</>
              : 'No cover yet. This stand-in shows on the shelf until there is one; the director makes one from the story before the first Director Boards or clips.'}
          </p>
          <div className="sc-cover-row">
            <button type="button" className="studio-btn-ghost" disabled={disabled} onClick={() => picker.current?.click()}
              data-testid="cover-art-upload-button">
              <ImagePlus size={15} aria-hidden="true" />{busy === 'upload' ? 'Adding…' : 'Upload an image'}
            </button>
            <input ref={picker} type="file" accept="image/png,image/jpeg,image/webp" hidden data-testid="cover-art-upload"
              onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ''; }} />
            <span className="sc-cover-hint">2:3 looks best. Drop an image on the cover too.</span>
          </div>
        </div>

        <form className="sc-cover-prompt" onSubmit={(e) => { e.preventDefault(); void render(); }}>
          <label>
            <span>Prompt a cover</span>
            <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} maxLength={2000} disabled={busy === 'render'}
              placeholder="What the cover should show: a moment, a mood, a composition. Leave it empty and the director composes one from the story."
              data-testid="cover-art-prompt" />
          </label>
          <label className="sc-cover-check">
            <input type="checkbox" checked={useStory && canUseStory} disabled={!canUseStory || busy === 'render'}
              onChange={(e) => setUseStory(e.target.checked)} data-testid="cover-art-use-story" />
            <span>{canUseStory ? 'Make it from the story’s cast, places and look' : 'Made from words alone until the style moodboard exists'}</span>
          </label>
          <p className="sc-cover-route" data-testid="cover-art-route"><b>Route:</b> {coverRouteLine(route)}</p>
          {error ? <p className="sc-cover-error" role="alert">{error}</p> : null}
          <div className="sc-cover-row">
            <button type="submit" className="studio-btn-primary" disabled={disabled} data-testid="cover-art-render">
              <Sparkles size={15} aria-hidden="true" />{busy === 'render' ? 'Rendering…' : showImage ? 'Render a new cover' : 'Render the cover'}
            </button>
            <span className="sc-cover-hint">Uses Higgsfield credits · one image{running && busy !== 'render' ? ' · waits for the stage that is running' : ''}</span>
          </div>
        </form>

        {cover?.history?.length ? (
          <div className="sc-cover-earlier">
            <h3>Earlier covers</h3>
            <div className="sc-cover-thumbs" role="list">
              {cover.history.map((item) => (
                <button key={item.path} type="button" role="listitem" className={`sc-cover-thumb${item.path === cover.file ? ' is-current' : ''}`}
                  disabled={disabled} onClick={() => void choose(item.path)} title="Use this cover" aria-label={`Use the cover ${item.path.split('/').pop()}`}>
                  {item.url ? <img src={item.url} alt="" loading="lazy" /> : null}
                </button>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
