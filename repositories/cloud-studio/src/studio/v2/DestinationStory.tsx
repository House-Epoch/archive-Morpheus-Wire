import { useState, type ChangeEvent, type FormEvent } from 'react';
import { TimeAnchorControls, type VoiceSelection, type PatchTimePointPayload } from './TimeAnchorControls';
import type { V2ProjectOverview } from './v2Api';
import { timeAnchorLabel } from './timingLabels';

type Props = {
  projectId: string;
  outputWorkspaceId: string | null;
  selectedShotId: string | null;
  story: V2ProjectOverview['story'] | null;
  busyAction: string | null;
  onIntakeFileOrText: (payload: { fileName: string; mimeType?: string; contentBase64?: string; text?: string }) => Promise<void>;
  onRunComprehend: () => Promise<void>;
  onAdoptProposal?: (proposalId: string) => Promise<void>;
  onSelectTp: (tpId: string) => void;
  onPatchTimePoint: (cmd: PatchTimePointPayload) => Promise<void>;
  onGenerateAudioFirst: (tpId: string, voice: VoiceSelection) => Promise<void>;
  onLoadVoices?: (cursor?: string) => Promise<{ voices: VoiceSelection[]; next_cursor?: string | null }>;
  onUploadSuppliedAudio?: (payload: { tpId: string; fileName: string; contentBase64: string }) => Promise<void>;
};

export function DestinationStory({
  projectId,
  outputWorkspaceId,
  selectedShotId,
  story,
  busyAction,
  onIntakeFileOrText,
  onRunComprehend,
  onAdoptProposal,
  onSelectTp,
  onPatchTimePoint,
  onGenerateAudioFirst,
  onLoadVoices,
  onUploadSuppliedAudio,
}: Props) {
  const [scriptDraft, setScriptDraft] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handleFilePick = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = '';
      for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
      const contentBase64 = btoa(bin);
      await onIntakeFileOrText({
        fileName: file.name,
        mimeType: file.type || 'application/octet-stream',
        contentBase64,
      });
      setStatusMsg(`Loaded ${file.name}`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Upload failed');
    }
  };

  const handleTextSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!scriptDraft.trim()) return;
    setErrMsg(null);
    setStatusMsg(null);
    try {
      await onIntakeFileOrText({ fileName: 'pasted-script.txt', text: scriptDraft.trim() });
      setStatusMsg('Script text saved');
      setScriptDraft('');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Intake failed');
    }
  };

  const timePoints = story?.timePoints ?? [];

  return (
    <section
      data-testid="dest-view-story"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h3 style={{ margin: 0, color: '#f4f6fa' }}>Story</h3>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: '#b9c6ff' }}>
            {story?.source_name
              ? `Source: ${story.source_name} (${story.word_count} words)`
              : 'No source uploaded yet'}
          </p>
        </div>
        <button
          type="button"
          className="splash-button"
          data-testid="story-comprehend-btn"
          disabled={busyAction === 'comprehend'}
          onClick={() => void onRunComprehend().catch((e) => setErrMsg(e instanceof Error ? e.message : 'Comprehend failed'))}
        >
          {busyAction === 'comprehend' ? 'Preparing…' : 'Prepare story'}
        </button>
      </div>

      {errMsg ? <p className="splash-error" role="alert" style={{ margin: 0 }}>{errMsg}</p> : null}
      {statusMsg ? <p role="status" style={{ margin: 0, color: '#b5f1d1', fontSize: 13 }}>{statusMsg}</p> : null}

      <div
        style={{
          padding: 12,
          borderRadius: 10,
          background: '#0f1529',
          border: '1px solid rgba(155, 170, 255, 0.24)',
          display: 'grid',
          gap: 10,
        }}
      >
        <label style={{ display: 'grid', gap: 6, fontSize: 13, color: '#f4f6fa' }}>
          <span>Upload script</span>
          <input
            type="file"
            accept=".docx,.pdf,.txt,.md,.fdx"
            data-testid="story-intake-file"
            onChange={(e) => void handleFilePick(e)}
            style={{ maxWidth: '100%', color: '#f4f6fa' }}
          />
        </label>

        <form onSubmit={(e) => void handleTextSubmit(e)} style={{ display: 'grid', gap: 8 }}>
          <textarea
            rows={3}
            value={scriptDraft}
            aria-label="Paste script text"
            data-testid="story-intake-textarea"
            onChange={(e) => setScriptDraft(e.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              background: '#0b1020',
              color: '#f4f6fa',
              border: '1px solid rgba(155, 170, 255, 0.35)',
              borderRadius: 8,
              padding: 8,
              fontFamily: 'inherit',
            }}
          />
          <div>
            <button type="submit" className="cc-btn-quiet" data-testid="story-intake-submit" disabled={!scriptDraft.trim() || busyAction === 'intake'}>
              Save script
            </button>
          </div>
        </form>
      </div>

      {story ? (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 12 }}>
          <span style={{ padding: '4px 10px', borderRadius: 999, background: '#0f1529', border: '1px solid rgba(155,170,255,0.25)', color: '#f4f6fa' }}>
            Scenes: {story.scenes.length}
          </span>
          <span style={{ padding: '4px 10px', borderRadius: 999, background: '#0f1529', border: '1px solid rgba(155,170,255,0.25)', color: '#f4f6fa' }}>
            Cast: {story.characters.map((c) => c.name).join(', ') || 'None'}
          </span>
          <span style={{ padding: '4px 10px', borderRadius: 999, background: '#0f1529', border: '1px solid rgba(155,170,255,0.25)', color: '#f4f6fa' }}>
            Locations: {story.locations.map((l) => l.name).join(', ') || 'None'}
          </span>
          <span style={{ padding: '4px 10px', borderRadius: 999, background: '#0f1529', border: '1px solid rgba(155,170,255,0.25)', color: '#f4f6fa' }}>
            Time-Points: {timePoints.length}
          </span>
        </div>
      ) : null}

      {story?.proposal && story.proposal.status !== 'adopted' ? (
        <div className="st-approve">
          <p>{story.proposal.coverage
            ? `${story.proposal.coverage.accepted} of ${story.proposal.coverage.expected} story beats read`
            : 'Story draft pending'}</p>
          {story.proposal.status === 'completed' && onAdoptProposal ? (
            <button type="button" className="splash-button" disabled={Boolean(busyAction)}
              onClick={() => void onAdoptProposal(story.proposal!.proposalId)
                .catch((err) => setErrMsg(err instanceof Error ? err.message : 'Story approval failed'))}>
              Use story draft
            </button>
          ) : null}
        </div>
      ) : null}

      <TimeAnchorControls
        projectId={projectId}
        outputWorkspaceId={outputWorkspaceId}
        timePoints={timePoints}
        selectedTpId={selectedShotId}
        onSelectTp={onSelectTp}
        onPatchTimePoint={onPatchTimePoint}
        onGenerateAudioFirst={onGenerateAudioFirst}
        onLoadVoices={onLoadVoices}
      />

      {onUploadSuppliedAudio && timePoints.length > 0 ? (
        <label
          style={{
            display: 'grid',
            gap: 6,
            padding: 10,
            borderRadius: 8,
            background: '#0f1529',
            border: '1px solid rgba(155, 170, 255, 0.2)',
            fontSize: 12,
            color: '#b9c6ff',
          }}
        >
          <span>Upload audio (.wav / .mp3)</span>
          <input
            type="file"
            accept=".wav,.mp3,.m4a,audio/*"
            data-testid="story-supplied-audio-file"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (!file) return;
              void file.arrayBuffer().then(async (buf) => {
                const bytes = new Uint8Array(buf);
                let bin = '';
                for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
                await onUploadSuppliedAudio({
                  tpId: selectedShotId ?? timePoints[0].tp_id,
                  fileName: file.name,
                  contentBase64: btoa(bin),
                });
                setStatusMsg(`Anchored supplied audio ${file.name}`);
              }).catch((err) => setErrMsg(err instanceof Error ? err.message : 'Supplied audio upload failed'));
            }}
          />
        </label>
      ) : null}

      {timePoints.length > 0 ? (
        <ul
          data-testid="story-tp-inspector"
          style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}
        >
          {timePoints.map((tp) => (
            <li
              key={tp.tp_id}
              data-testid={`tp-row-${tp.tp_id}`}
              style={{
                padding: 10,
                borderRadius: 8,
                background: '#0f1529',
                border: '1px solid rgba(155, 170, 255, 0.2)',
                display: 'grid',
                gap: 4,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <strong style={{ color: '#f4f6fa' }}>
                  {tp.tp_id} · {tp.label || `Beat ${tp.ordinal}`}
                </strong>
                <span style={{ fontSize: 12, color: '#8df0ff' }}>
                  {tp.duration_seconds}s · {timeAnchorLabel(tp.timeAnchorMode)}
                </span>
              </div>
              {tp.action_summary ? (
                <p style={{ margin: 0, fontSize: 13, color: '#b9c6ff' }}>{tp.action_summary}</p>
              ) : null}
              {tp.dialogue?.length ? (
                <p style={{ margin: 0, fontSize: 12, color: '#e4e8f4' }}>
                  {tp.dialogue.map((d) => `${d.speaker}: "${d.text}"`).join(' · ')}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
