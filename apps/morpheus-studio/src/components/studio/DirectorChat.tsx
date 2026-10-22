import { useCallback, useEffect, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react';
import { ArrowUp, Check, Crosshair, FileText, Image as ImageIcon, LogIn, Music, Paperclip, RotateCcw, Video, X } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import { selectionLabel, useChatModel } from '../../store/chatModel';
import { BrandMark } from './BrandMark';
import { announceStageRun } from '../../lib/stageRun';
import { projectRelativePath, takeFirstTurn } from './directorTurns';
import { resultKind, studioMedia } from './studioMedia';
import { ChatResults } from './ChatResults';
import { coverRouteLine } from './coverArt';
import { HelpButton } from '../tour/HelpButton';

/**
 * The director chat drives a local project. Turns run through the CLI picked in
 * the top bar; the director's actions run free authoring stages right away and
 * put paid media behind an approval card in the conversation.
 */

const STAGE_LABEL: Record<string, string> = {
  story: 'Story Atom', world: 'World', scenes: 'Scenes', shots: 'Shots', stitch: 'Final cut', moodboard: 'Style moodboard',
  references: 'Reference plates', cover: 'Cover art', frames: 'Director Boards', video: 'Video', voiceover: 'Voiceover', clip_edit: 'Surgical clip edit',
};
// What a redo remakes, per paid stage.
const REDO_UNIT: Record<string, string> = { references: 'plate', frames: 'board', video: 'clip', clip_edit: 'clip segment' };
const STARTERS = ['Music video from a track', 'Short film from a script', 'Comic book', 'Trailer'];
const MAX_UPLOAD_BYTES = 256 * 1024 * 1024;

interface StageRun { stage: string; percent: number; message: string }

// Only a message about the CLI itself offers Connect; a program fault (a Python exception) is never a sign-in
// problem, whatever stage it stopped. Whole words, so "clip" and "authoring" are not mistaken for CLI and auth.
function isCliOperationalMessage(message: DirectorChatMessage): boolean {
  if (message.role !== 'error') return false;
  if (/\b[A-Z]\w*(?:Error|Exception)\b:|Traceback/.test(message.content)) return false;
  return /\bcli\b|not installed|not connected|sign[- ]?in|signed out|\bauth(?:entication|orization)?\b|\blog ?in\b|unauthori[sz]ed|expired|did not answer|empty reply/i.test(message.content);
}

function KindIcon({ kind, size = 14 }: { kind?: string; size?: number }) {
  if (kind === 'image') return <ImageIcon size={size} aria-hidden="true" />;
  if (kind === 'audio') return <Music size={size} aria-hidden="true" />;
  if (kind === 'video') return <Video size={size} aria-hidden="true" />;
  return <FileText size={size} aria-hidden="true" />;
}

function asList<T>(value: T[] | null | undefined): T[] {
  return Array.isArray(value) ? value : [];
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '');
    reader.readAsDataURL(file);
  });
}

function renderText(text: string) {
  // Paragraphs and **bold** only: replies are short conversational text.
  return text.split(/\n{2,}/).map((para, i) => (
    <p key={i}>
      {para.split(/(\*\*[^*]+\*\*)/g).map((part, j) =>
        part.startsWith('**') && part.endsWith('**') ? <strong key={j}>{part.slice(2, -2)}</strong> : <span key={j}>{part}</span>)}
    </p>
  ));
}

export function DirectorChat({ projectDir }: { projectDir: string }) {
  const api = window.electronAPI;
  const { selection, providers, loaded, loadProviders } = useChatModel();
  const selectedItems = useMorpheusStore((s) => s.selectedItems);
  const clearSelection = useMorpheusStore((s) => s.clearSelection);
  const toggleItemSelection = useMorpheusStore((s) => s.toggleItemSelection);
  const studio = useMorpheusStore((s) => s.studio);

  const [messages, setMessages] = useState<DirectorChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [openedProject, setOpenedProject] = useState('');
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<DirectorChatAttachment[]>([]);
  const [uploading, setUploading] = useState(0);
  const [thinking, setThinking] = useState(false);
  const [stageRun, setStageRun] = useState<StageRun | null>(null);
  const [decided, setDecided] = useState<Record<string, 'approved' | 'declined'>>({});
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [cliAuth, setCliAuth] = useState<CliAuthStatus | null>(null);
  const [connectingCli, setConnectingCli] = useState(false);
  const [cliSetupStatus, setCliSetupStatus] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const busyRef = useRef(false);
  const activeStageRef = useRef<string | null>(null);
  const dirRef = useRef(projectDir);
  const openedRef = useRef('');
  dirRef.current = projectDir;

  const label = selectionLabel(providers, selection);
  const currentProvider = providers.find((p) => p.providerId === selection.provider);
  const cliSignedIn = cliAuth?.clis?.[selection.provider]?.signed_in;

  const refreshCliAuth = useCallback(() => {
    void api?.getCliAuth?.().then(setCliAuth).catch(() => setCliAuth(null));
  }, [api]);

  useEffect(() => {
    setCliSetupStatus(null);
    refreshCliAuth();
  }, [selection.provider, refreshCliAuth]);

  const connectCurrentCli = async () => {
    if (!api?.runCliSetup || connectingCli) return;
    setConnectingCli(true);
    setCliSetupStatus('Opening browser sign-in — finish connecting in your browser…');
    try {
      const step = currentProvider && !currentProvider.installed ? 'install' : 'login';
      const outcome = await api.runCliSetup(selection.provider, step);
      setCliSetupStatus(outcome?.timedOut ? 'Still waiting for browser sign-in…' : outcome?.ok ? 'Connected — rechecking…' : 'Check the sign-in window to finish.');
    } catch (error) {
      setCliSetupStatus(error instanceof Error ? error.message : String(error));
    } finally {
      setConnectingCli(false);
      void loadProviders();
      refreshCliAuth();
    }
  };

  const openProviderMenu = () => {
    const switcher = document.querySelector<HTMLButtonElement>('[data-testid="model-switcher"]');
    if (switcher) {
      switcher.focus();
      switcher.click();
    }
  };

  // Shift-clicked media in the showcase becomes what the next message points at.
  const targets: (DirectorChatTarget & { thumb?: string })[] = useMemo(() => {
    const media = studioMedia(studio);
    return asList(selectedItems).map((item) => {
      const found = media.get(item.id);
      return { id: item.id, label: item.name, kind: item.type, thumb: found?.thumb ?? undefined, path: projectRelativePath(found?.url) };
    });
  }, [selectedItems, studio]);

  const refresh = useCallback(async () => {
    if (!api?.chatHistory) return;
    const result = await api.chatHistory(projectDir);
    if (dirRef.current === projectDir) setMessages(result?.messages ?? []);
  }, [api, projectDir]);

  useEffect(() => {
    setLoading(true);
    setMessages([]);
    setPending([]);
    setDecided({});
    refresh().catch(() => setNotice('The conversation could not be read.')).finally(() => setLoading(false));
  }, [refresh]);

  useEffect(() => {
    if (loading || !loaded || !api?.chatOpen || openedRef.current === projectDir) return;
    openedRef.current = projectDir;
    busyRef.current = true;
    setThinking(true);
    const opened = projectDir;
    void api.chatOpen({ projectDir, ...selection }).then(result => {
      if (dirRef.current !== opened) return;
      if (result.messages) setMessages(result.messages);
      if (!result.ok) setNotice(result.error || 'Pending work could not resume.');
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
    }).catch(error => {
      if (dirRef.current === opened) setNotice(String(error));
    }).finally(() => {
      if (dirRef.current === opened) { busyRef.current = false; setThinking(false); setOpenedProject(opened); }
    });
  }, [api, loading, loaded, projectDir, selection]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el && typeof el.scrollTo === 'function') el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
  }, [messages, thinking, stageRun]);

  // ----- attachments -------------------------------------------------------
  const uploadFiles = useCallback(async (files: File[]): Promise<DirectorChatAttachment[]> => {
    if (!api || files.length === 0) return [];
    const tooBig = files.find((f) => f.size > MAX_UPLOAD_BYTES);
    if (tooBig) throw new Error(`${tooBig.name} is larger than 256 MB.`);
    setUploading((n) => n + files.length);
    try {
      const paths = files.map((f) => api.getPathForFile?.(f) || '');
      const result = paths.every(Boolean)
        ? await api.chatAttach(projectDir, paths)
        : await api.chatUpload(projectDir, await Promise.all(files.map(async (f) => ({ name: f.name, data: await readAsBase64(f) }))));
      if (!result?.ok) throw new Error(result?.error || 'Those files could not be added.');
      return result.attachments ?? [];
    } finally {
      setUploading((n) => Math.max(0, n - files.length));
    }
  }, [api, projectDir]);

  const addFiles = useCallback(async (files: File[]) => {
    try {
      const added = await uploadFiles(files);
      setPending((list) => [...list, ...added]);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    }
  }, [uploadFiles]);

  const addFromPicker = async () => {
    if (api?.isElectron && api.selectFiles) {
      const paths = await api.selectFiles();
      if (!paths.length) return;
      setUploading((n) => n + paths.length);
      try {
        const result = await api.chatAttach(projectDir, paths);
        if (!result?.ok) throw new Error(result?.error || 'Those files could not be added.');
        setPending((list) => [...list, ...(result.attachments ?? [])]);
      } catch (error) {
        setNotice(error instanceof Error ? error.message : String(error));
      } finally {
        setUploading((n) => Math.max(0, n - paths.length));
      }
      return;
    }
    fileInputRef.current?.click();
  };

  // Drop files anywhere in the window.
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
    const enter = (e: DragEvent) => { if (!hasFiles(e)) return; depth += 1; setDragging(true); };
    const over = (e: DragEvent) => { if (hasFiles(e)) e.preventDefault(); };
    const leave = (e: DragEvent) => { if (!hasFiles(e)) return; depth = Math.max(0, depth - 1); if (!depth) setDragging(false); };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      // Entity cards take their own reference drops; everything else lands in chat.
      if ((e.target as HTMLElement | null)?.closest?.('[data-reference-drop]')) { depth = 0; setDragging(false); return; }
      e.preventDefault();
      depth = 0;
      setDragging(false);
      void addFiles(Array.from(e.dataTransfer?.files ?? []));
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragover', over);
    window.addEventListener('dragleave', leave);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragover', over);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('drop', drop);
    };
  }, [addFiles]);

  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const files = Array.from(e.clipboardData.files ?? []);
    if (files.length) { e.preventDefault(); void addFiles(files); }
  };

  // ----- turns and stages -------------------------------------------------
  const sendTurn = useCallback(async (payload: { text: string; attachments: DirectorChatAttachment[]; targets: DirectorChatTarget[]; continue?: boolean }) => {
    if (!api?.chatSend) return;
    setThinking(true);
    try {
      const result = await api.chatSend({
        projectDir, provider: selection.provider, model: selection.model, effort: selection.effort, ...payload,
      } as Parameters<ElectronAPI['chatSend']>[0]);
      await refresh();
      return result;
    } finally {
      setThinking(false);
    }
  }, [api, projectDir, selection, refresh]);

  // How a stage ended: done, failed (the director gets a turn), or stopped by the creator.
  const runStage = useCallback(async (stage: string, authorized: boolean, redo: string[] = []): Promise<'done' | 'failed' | 'stopped'> => {
    if (!api?.runStage) return 'failed';
    const name = STAGE_LABEL[stage] ?? stage;
    activeStageRef.current = stage;
    setStageRun({ stage, percent: 0, message: 'Starting…' });
    const off = api.onPipelineProgress?.((p) => setStageRun({ stage, percent: Math.max(0, Math.min(100, Number(p.percent) || 0)), message: p.message || '' }));
    announceStageRun({ active: true, stage });
    let outcome: 'done' | 'failed' | 'stopped' = 'failed';
    try {
      const result = await api.runStage({
        projectDir, stage, authorized, redo,
        provider: selection.provider, model: selection.model, effort: selection.effort,
      });
      outcome = result?.cancelled ? 'stopped' : 'done';
      await api.chatRecord(projectDir, outcome === 'stopped' ? `${name} stopped at your request.` : `${name} finished.`);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      await api.chatRecord(projectDir, `${name} stopped: ${message}`, 'error', stage).catch(() => undefined);
    } finally {
      off?.();
      activeStageRef.current = null;
      setStageRun(null);
      announceStageRun({ active: false, stage });
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
      await refresh();
    }
    return outcome;
  }, [api, projectDir, selection, refresh]);

  const stopStage = async () => {
    const state = await api?.getLocalRunState(projectDir).catch(() => null);
    if (state?.active_run) await api?.cancelStage(state.active_run.run_id).catch(() => undefined);
  };

  // Run what the director asked for: free stages now, paid ones wait for approval.
  // After a stage stops the director gets one turn to recover; a second stop in
  // a row waits for the creator instead of looping.
  const handleActions = useCallback(async (actions: DirectorChatAction[] = [], recovering = false) => {
    if (actions.some((a) => a.type === 'update_brief' || a.type === 'graph_node' || a.type === 'set_master_audio' || a.type === 'set_cut' || a.type === 'generate_cover')) {
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
    }
    // Launching Story Atom runs its whole authoring pass as one stage.
    const stage = actions.some((a) => a.type === 'launch_story_atom') ? 'story'
      : actions.find((a): a is Extract<DirectorChatAction, { type: 'run_stage' }> => a.type === 'run_stage')?.stage;
    if (!stage) return;
    const outcome = await runStage(stage, false);
    if (outcome === 'stopped' || (outcome === 'failed' && recovering)) return;
    // Hand the result back so the conversation keeps moving on its own.
    const next = await sendTurn({ text: '', attachments: [], targets: [], continue: true });
    if (next?.ok) await handleActions(next.actions, outcome === 'failed');
  }, [runStage, sendTurn]);

  // Re-attach to a stage that was already running when the chat opened (the app
  // reloaded or the window was reopened), then pick the conversation back up.
  useEffect(() => {
    if (loading || !api?.getLocalRunState) return;
    let cancelled = false;
    let timer: number | undefined;
    let off: (() => void) | undefined;
    // Report how a stage ended and let the director take it from there.
    const settle = async (stage: string, ok: boolean, error?: string | null) => {
      const name = STAGE_LABEL[stage] ?? stage;
      await api.chatRecord(projectDir, ok ? `${name} finished.` : `${name} stopped: ${error || 'no result'}`, ok ? 'activity' : 'error', stage);
      await refresh();
      if (cancelled) return;
      const next = await sendTurn({ text: '', attachments: [], targets: [], continue: true });
      if (next?.ok && !cancelled) await handleActions(next.actions, !ok);
    };
    // A stage that ended while this chat was closed still owes the director a turn.
    const settleIfUnreported = async (last: LocalRunOutcome | null | undefined) => {
      if (!last || last.outcome === 'cancelled') return;
      // Another window may have reported it already: read the transcript as it is now.
      const latest = (await api.chatHistory(projectDir).catch(() => null))?.messages ?? messages;
      const lastAt = Date.parse(latest[latest.length - 1]?.at ?? '') || 0;
      if (!lastAt || Date.parse(last.at) <= lastAt) return;
      await settle(last.stage, last.outcome === 'succeeded', last.error);
    };
    void (async () => {
      let state: Awaited<ReturnType<ElectronAPI['getLocalRunState']>> | null = null;
      try { state = await api.getLocalRunState(projectDir); } catch { return; }
      if (cancelled || activeStageRef.current || busyRef.current) return;
      const stage = state?.active_run?.stage;
      busyRef.current = true;
      if (!stage) {
        try { await settleIfUnreported(state?.last_run); } finally { busyRef.current = false; }
        return;
      }
      activeStageRef.current = stage;
      setStageRun({ stage, percent: 0, message: 'Still running…' });
      announceStageRun({ active: true, stage });
      off = api.onPipelineProgress?.((p) => setStageRun({ stage, percent: Math.max(0, Math.min(100, Number(p.percent) || 0)), message: p.message || '' }));
      const poll = async () => {
        if (cancelled) return;
        let next: Awaited<ReturnType<ElectronAPI['getLocalRunState']>> | null = null;
        try { next = await api.getLocalRunState(projectDir); } catch { timer = window.setTimeout(poll, 4000); return; }
        if (next?.active_run) { timer = window.setTimeout(poll, 3000); return; }
        off?.();
        activeStageRef.current = null;
        setStageRun(null);
        announceStageRun({ active: false, stage });
        try {
          window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
          await settleIfUnreported(next?.last_run);
        } finally {
          busyRef.current = false;
        }
      };
      timer = window.setTimeout(poll, 3000);
    })();
    return () => { cancelled = true; if (timer) window.clearTimeout(timer); off?.(); };
    // Runs once per opened project; the callbacks read the latest state through refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading, projectDir]);

  const sendWith = useCallback(async (text: string, attachments: DirectorChatAttachment[], pointing: DirectorChatTarget[]) => {
    busyRef.current = true;
    // Show the message immediately; the transcript reload replaces it.
    setMessages((list) => [...list, { id: `local_${Date.now()}`, role: 'user', content: text, at: new Date().toISOString(), attachments, targets: pointing }]);
    try {
      const result = await sendTurn({ text, attachments, targets: pointing });
      if (result?.ok) await handleActions(result.actions);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
      await refresh().catch(() => undefined);
    } finally {
      busyRef.current = false;
    }
  }, [sendTurn, handleActions, refresh]);

  const send = async () => {
    const text = draft.trim();
    if (busyRef.current || uploading || (!text && pending.length === 0)) return;
    const attachments = pending;
    const pointing = targets.map(({ id, label, kind, path }) => ({ id, label, kind, path }));
    setDraft('');
    setPending([]);
    clearSelection();
    setNotice(null);
    await sendWith(text, attachments, pointing);
  };

  // A project created with a first message starts talking straight away.
  useEffect(() => {
    if (loading || (api?.chatOpen && openedProject !== projectDir) || busyRef.current) return;
    const turn = takeFirstTurn(projectDir);
    if (!turn) return;
    void (async () => {
      try {
        const attachments = await uploadFiles(turn.files);
        await sendWith(turn.text.trim(), attachments, []);
      } catch (error) {
        setNotice(error instanceof Error ? error.message : String(error));
      }
    })();
  }, [api, loading, openedProject, projectDir, uploadFiles, sendWith]);

  const retry = async (message: DirectorChatMessage) => {
    const original = messages.find((m) => m.id === message.replyTo);
    if (busyRef.current) return;
    busyRef.current = true;
    try {
      const result = original
        ? await sendTurn({ text: original.content, attachments: original.attachments ?? [], targets: original.targets ?? [] })
        : await sendTurn({ text: '', attachments: [], targets: [], continue: true });
      if (result?.ok) await handleActions(result.actions);
    } finally {
      busyRef.current = false;
    }
  };

  const approve = async (key: string, stage: string, title: string, redo: string[] = []) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setDecided((d) => ({ ...d, [key]: 'approved' }));
    try {
      await api?.chatRecord(projectDir, `Approved: ${title}.`);
      await refresh();
      const outcome = await runStage(stage, true, redo);
      if (outcome === 'stopped') return;
      const next = await sendTurn({ text: '', attachments: [], targets: [], continue: true });
      if (next?.ok) await handleActions(next.actions, outcome === 'failed');
    } finally {
      busyRef.current = false;
    }
  };

  const decline = async (key: string, title: string) => {
    setDecided((d) => ({ ...d, [key]: 'declined' }));
    await api?.chatRecord(projectDir, `Not now: ${title}.`).catch(() => undefined);
    await refresh();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  };

  const busy = thinking || Boolean(stageRun);
  const lastAssistantId = [...messages].reverse().find((m) => m.role === 'assistant')?.id;
  const lastCliIssueId = [...messages].reverse().find(isCliOperationalMessage)?.id;
  const cliDisconnected = loaded && ((currentProvider && !currentProvider.installed) || cliSignedIn === false);
  // Each kind of result shows its media once, under the latest line that made it.
  const latestResult = new Map<string, string>();
  for (const m of messages) {
    const kind = m.role === 'activity' ? resultKind(m.content) : null;
    if (kind) latestResult.set(kind, m.id);
  }
  // Decisions live in the transcript as activity lines, so cards keep them across reloads.
  // A decision belongs to the latest card with its title shown before it, so asking
  // again for the same stage makes a fresh card rather than one already decided.
  const recorded = new Map<string, 'approved' | 'declined'>();
  const openCards = new Map<string, string>();
  for (const m of messages) {
    if (m.role === 'assistant') {
      (m.actions ?? []).forEach((a, i) => { if (a.type === 'request_approval') openCards.set(a.title, `${m.id}:${i}`); });
      continue;
    }
    if (m.role !== 'activity') continue;
    const hit = /^(Approved|Not now): (.+)\.$/.exec(m.content);
    const card = hit ? openCards.get(hit[2]) : undefined;
    if (hit && card) {
      recorded.set(card, hit[1] === 'Approved' ? 'approved' : 'declined');
      openCards.delete(hit[2]);
    }
  }

  return (
    <section className="studio-chat" aria-label="Director chat" data-testid="director-chat">
      <div ref={scrollRef} className="studio-chat-scroll" aria-live="polite">
        {loading ? <div className="studio-chat-loading" role="status">Opening the conversation…</div> : null}
        {!loading && messages.length === 0 ? (
          <div className="studio-chat-empty">
            <div className="studio-chat-avatar" aria-hidden="true"><BrandMark size={18} /></div>
            <div className="studio-chat-empty-body">
              <p className="studio-chat-empty-title">What are we making?</p>
              <p>Tell me the idea, what kind of piece it is and how it should look. Drop in anything you already have — a track, a script, sketches, photos.</p>
              <div className="studio-chip-row">
                {STARTERS.map((starter) => (
                  <button key={starter} type="button" className="studio-chip" onClick={() => { setDraft(`${starter}: `); inputRef.current?.focus(); }}>{starter}</button>
                ))}
              </div>
            </div>
          </div>
        ) : null}

        {messages.map((message) => {
          if (message.role === 'user') {
            return (
              <div key={message.id} className="studio-msg studio-msg-user" data-testid="chat-user-message">
                {(message.attachments?.length || message.targets?.length) ? (
                  <div className="studio-msg-files">
                    {message.targets?.map((t) => (
                      <span key={`t-${t.id}`} className="studio-file-chip is-target"><Crosshair size={12} aria-hidden="true" />{t.label}</span>
                    ))}
                    {message.attachments?.map((a) => (
                      <span key={a.path} className="studio-file-chip"><KindIcon kind={a.kind} />{a.name}</span>
                    ))}
                  </div>
                ) : null}
                {message.content ? <div className="studio-bubble">{message.content}</div> : null}
              </div>
            );
          }
          if (message.role === 'activity') {
            const kind = resultKind(message.content);
            return (
              <div key={message.id} className="studio-activity-block">
                <div className="studio-activity" data-testid="chat-activity"><span aria-hidden="true" />{message.content}</div>
                {kind && studio && latestResult.get(kind) === message.id ? <ChatResults kind={kind} studio={studio} /> : null}
              </div>
            );
          }
          if (message.role === 'error') {
            if (isCliOperationalMessage(message)) {
              if (message.id !== lastCliIssueId) return null;
              return (
                <div key={message.id} className="studio-cli-prompt" role="status" data-testid="chat-cli-prompt">
                  <div className="studio-cli-prompt-body">
                    <strong>Current selected CLI ({label.cli}) is not connected</strong>
                    <p>Current selected CLI ({label.cli}) is not connected. Please connect below or select a different provider up above.</p>
                    {cliSetupStatus ? <small className="studio-cli-prompt-note">{cliSetupStatus}</small> : null}
                  </div>
                  <div className="studio-cli-prompt-actions">
                    <button type="button" className="studio-btn-primary is-sm" disabled={connectingCli} onClick={() => void connectCurrentCli()} data-testid="chat-cli-connect">
                      <LogIn size={13} aria-hidden="true" />
                      {connectingCli ? 'Connecting…' : currentProvider && !currentProvider.installed ? `Install & connect ${label.cli}` : `Connect ${label.cli}`}
                    </button>
                    <button type="button" className="studio-btn-ghost is-sm" onClick={openProviderMenu} data-testid="chat-cli-switch">
                      Select a different provider
                    </button>
                    <button type="button" className="studio-btn-ghost is-sm" onClick={() => void retry(message)} disabled={busy}>
                      <RotateCcw size={13} aria-hidden="true" />Try again
                    </button>
                  </div>
                </div>
              );
            }
            return (
              <div key={message.id} className="studio-error" role="alert" data-testid="chat-error">
                <span>{message.content}</span>
                <button type="button" onClick={() => void retry(message)} disabled={busy}><RotateCcw size={13} aria-hidden="true" />Retry</button>
              </div>
            );
          }
          const approvals = (message.actions ?? []).filter((a): a is Extract<DirectorChatAction, { type: 'request_approval' }> => a.type === 'request_approval');
          return (
            <div key={message.id} className="studio-msg studio-msg-director" data-testid="chat-director-message">
              <div className="studio-chat-avatar" aria-hidden="true"><BrandMark size={18} /></div>
              <div className="studio-msg-body">
                <div className="studio-msg-text">{renderText(message.content)}</div>
                {approvals.map((a, i) => {
                  const key = `${message.id}:${i}`;
                  const state = decided[key] ?? recorded.get(key);
                  const stale = message.id !== lastAssistantId && !state;
                  return (
                    <div key={key} className="studio-approval" data-testid="chat-approval">
                      <strong>{a.title}</strong>
                      {a.summary ? <p>{a.summary}</p> : null}
                      {a.stage === 'voiceover' && a.script?.length ? (
                        <ol className="studio-approval-script">
                          {a.script.map((line, j) => <li key={j}>{line.voice ? <b>{line.voice}</b> : null}{line.text}</li>)}
                        </ol>
                      ) : null}
                      {a.stage === 'cover' && a.plan ? (
                        <p className="studio-approval-meta">{coverRouteLine({ ...a.plan, ingredients: a.plan.ingredients.map((i) => i.name) })}</p>
                      ) : null}
                      <p className="studio-approval-meta">
                        {STAGE_LABEL[a.stage]}{a.redo?.length ? ` · redoes ${a.redo.includes('all') ? 'all of them' : `${a.redo.length} ${REDO_UNIT[a.stage] ?? 'item'}${a.redo.length === 1 ? '' : 's'}`}` : ''} · uses Higgsfield credits
                      </p>
                      {state ? (
                        <span className="studio-approval-state"><Check size={13} aria-hidden="true" />{state === 'approved' ? 'Approved' : 'Not now'}</span>
                      ) : stale ? null : (
                        <div className="studio-approval-actions">
                          <button type="button" className="studio-btn-primary" disabled={busy} onClick={() => void approve(key, a.stage, a.title, a.redo)}>Render</button>
                          <button type="button" className="studio-btn-ghost" disabled={busy} onClick={() => void decline(key, a.title)}>Not now</button>
                        </div>
                      )}
                    </div>
                  );
                })}
                {message.model ? <span className="studio-msg-meta">{message.model}</span> : null}
              </div>
            </div>
          );
        })}

        {!loading && cliDisconnected && !lastCliIssueId ? (
          <div className="studio-cli-prompt" role="status" data-testid="chat-cli-prompt">
            <div className="studio-cli-prompt-body">
              <strong>Current selected CLI ({label.cli}) is not connected</strong>
              <p>Current selected CLI ({label.cli}) is not connected. Please connect below or select a different provider up above.</p>
              {cliSetupStatus ? <small className="studio-cli-prompt-note">{cliSetupStatus}</small> : null}
            </div>
            <div className="studio-cli-prompt-actions">
              <button type="button" className="studio-btn-primary is-sm" disabled={connectingCli} onClick={() => void connectCurrentCli()} data-testid="chat-cli-connect">
                <LogIn size={13} aria-hidden="true" />
                {connectingCli ? 'Connecting…' : currentProvider && !currentProvider.installed ? `Install & connect ${label.cli}` : `Connect ${label.cli}`}
              </button>
              <button type="button" className="studio-btn-ghost is-sm" onClick={openProviderMenu} data-testid="chat-cli-switch">
                Select a different provider
              </button>
            </div>
          </div>
        ) : null}

        {stageRun ? (
          <div className="studio-live" role="status" data-testid="chat-stage-run">
            <span className="studio-pulse" aria-hidden="true" />
            <span className="studio-live-label">{STAGE_LABEL[stageRun.stage] ?? stageRun.stage}<small>{stageRun.message}</small></span>
            <span className="studio-live-bar" aria-hidden="true"><span style={{ width: `${stageRun.percent}%` }} /></span>
            <span className="studio-live-pct">{Math.round(stageRun.percent)}%</span>
            <button type="button" className="studio-btn-ghost is-sm" onClick={() => void stopStage()} data-testid="chat-stage-stop">Stop</button>
          </div>
        ) : null}
        {thinking ? (
          <div className="studio-thinking" role="status" data-testid="chat-thinking">
            <span className="studio-dots" aria-hidden="true"><i /><i /><i /></span>{label.cli}{label.model ? ` · ${label.model}` : ''} is working in this project folder
          </div>
        ) : null}
      </div>

      <div className="studio-composer-wrap">
        {notice ? <div className="studio-notice" role="alert">{notice}<button type="button" aria-label="Dismiss" onClick={() => setNotice(null)}><X size={13} /></button></div> : null}
        <div className="studio-composer">
          <HelpButton docked />
          {(targets.length || pending.length || uploading) ? (
            <div className="studio-composer-chips">
              {targets.map((t) => (
                <span key={t.id} className="studio-file-chip is-target" data-testid="chat-target-chip">
                  {t.thumb ? <img src={t.thumb} alt="" /> : <Crosshair size={12} aria-hidden="true" />}
                  {t.label}
                  <button type="button" aria-label={`Stop pointing at ${t.label}`}
                    onClick={() => toggleItemSelection({ id: t.id, name: t.label, type: t.kind as never }, true)}><X size={12} /></button>
                </span>
              ))}
              {pending.map((a) => (
                <span key={a.path} className="studio-file-chip" data-testid="chat-pending-attachment">
                  <KindIcon kind={a.kind} />{a.name}
                  <button type="button" aria-label={`Remove ${a.name}`} onClick={() => setPending((list) => list.filter((p) => p.path !== a.path))}><X size={12} /></button>
                </span>
              ))}
              {uploading ? <span className="studio-file-chip is-loading" role="status">Adding {uploading} file{uploading === 1 ? '' : 's'}…</span> : null}
            </div>
          ) : null}
          <label htmlFor="studio-chat-input" className="sr-only">Message the director</label>
          <textarea
            id="studio-chat-input"
            ref={inputRef}
            rows={2}
            value={draft}
            placeholder="Message the director — shift-click any media to point at it"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            data-testid="chat-input"
          />
          <div className="studio-composer-bar">
            <button type="button" className="studio-icon-btn" aria-label="Attach files" onClick={() => void addFromPicker()} data-testid="chat-attach">
              <Paperclip size={18} />
            </button>
            <input ref={fileInputRef} type="file" multiple hidden data-testid="chat-file-input" onChange={(e) => { void addFiles(Array.from(e.target.files ?? [])); e.target.value = ''; }} />
            <button type="button" className="studio-send" aria-label="Send" data-testid="chat-send"
              disabled={(!draft.trim() && pending.length === 0) || Boolean(uploading) || thinking}
              onClick={() => void send()}>
              <ArrowUp size={18} />
            </button>
          </div>
        </div>
      </div>

      {dragging ? (
        <div className="studio-drop-overlay" aria-hidden="true">
          <div><p>Drop to add to the chat</p><span>audio · scripts · pdf · images · video</span></div>
        </div>
      ) : null}
    </section>
  );
}
