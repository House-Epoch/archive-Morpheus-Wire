export const LEGACY_CONVERSATION_ID = 'conversation_legacy';
export const WORKSPACE_PILLARS = Object.freeze(['output', 'aspect_ratio', 'scope', 'media_style']);
const OUTPUTS = ['film', 'trailer', 'social', 'comic', 'music_video', 'product_showcase', 'custom'];
const ASPECTS = ['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4'];
const LABELS = { film: 'Film', trailer: 'Trailer', social: 'Social', comic: 'Comic', music_video: 'Music video', product_showcase: 'Product showcase', custom: 'Custom' };
const STYLE_LABELS = {
  real: 'Live Action', live_action: 'Live Action', photorealistic: 'Live Action',
  anime: 'Anime', comic: 'Comic Book', comic_book: 'Comic Book', noir: 'Noir', '3d': '3D Animation',
};
const error = (status, message) => Object.assign(new Error(message), { status });

export function styleLabel(style) {
  if (typeof style !== 'string' || !style.trim()) return '';
  const clean = style.trim().replace(/^media_style_/, '');
  const key = clean.toLowerCase().replace(/[\s-]+/g, '_');
  if (STYLE_LABELS[key]) return STYLE_LABELS[key];
  return clean.replace(/[_-]+/g, ' ').replace(/\b[a-z]/g, c => c.toUpperCase());
}

export function formatWorkspaceTitle({ output, aspect_ratio, media_style, scope_label } = {}) {
  const base = `${LABELS[output] ?? output} · ${aspect_ratio}`;
  const style = media_style ? styleLabel(media_style) : '';
  const scope = typeof scope_label === 'string' && scope_label.trim() ? scope_label.trim() : '';
  return `${base}${style ? ' · ' + style : ''}${scope ? ' — ' + scope : ''}`;
}

// Story Atom returns a workspace's id as `id` (its row); older readers may say `workspace_id`. Its aspect_ratio null means the 16:9 default.
export const workspaceIdOf = ws => (typeof ws?.id === 'string' && ws.id.startsWith('workspace_') ? ws.id : typeof ws?.workspace_id === 'string' && ws.workspace_id ? ws.workspace_id : null);
export const aspectOf = ws => ws?.aspect_ratio ?? '16:9';
// Only a media_style node id goes to Story Atom; a style word ("anime") is a Studio label for the title and the pillar check.
export const styleNode = v => typeof v === 'string' && /^media_style_[a-z0-9_]+$/.test(v.trim());
const normalizeStyle = v => (typeof v === 'string' && v.trim() ? v.trim().toLowerCase().replace(/^media_style_/, '').replace(/[\s-]+/g, '_') : null);
const normalizePoints = v => (Array.isArray(v) ? v.map(x => String(x).trim()).filter(Boolean) : []);

/**
 * Evaluate whether incoming workspace settings cross the 4-Pillar boundary
 * (output, aspect_ratio, scope, media_style) relative to an established workspace conversation.
 */
export function pillarsChanged(current, next = {}) {
  if (!current || !current.workspace_id) return { changed: false, changedPillars: [] };
  const changedPillars = [];
  if (next.output !== undefined && next.output !== current.output) changedPillars.push('output');
  if (next.aspect_ratio !== undefined && next.aspect_ratio !== current.aspect_ratio) changedPillars.push('aspect_ratio');
  const runtimeChanged = next.runtime_seconds !== undefined && next.runtime_seconds !== (current.runtime_seconds ?? undefined);
  const scopeLabelChanged = next.scope_label !== undefined && (next.scope_label || null) !== (current.scope_label || null);
  const pointsChanged = Array.isArray(next.time_points) &&
    JSON.stringify(normalizePoints(next.time_points)) !== JSON.stringify(normalizePoints(current.time_points));
  if (runtimeChanged || scopeLabelChanged || pointsChanged) changedPillars.push('scope');
  if (next.media_style !== undefined && normalizeStyle(next.media_style) !== normalizeStyle(current.media_style)) {
    changedPillars.push('media_style');
  }
  return { changed: changedPillars.length > 0, changedPillars };
}

export function conversationId(value) {
  if (value === undefined || value === null || value === '') return LEGACY_CONVERSATION_ID;
  if (typeof value !== 'string' || !/^conversation_(?:legacy|[a-f0-9]{32})$/.test(value)) throw error(400, 'invalid_conversation');
  return value;
}
export function conversationKey(user, project, id) {
  return id === LEGACY_CONVERSATION_ID ? `${user}:${project}` : `${user}:${project}:${id}`;
}

// The original APIs retain their actor/project signatures. Only these private
// transcript and pending-state methods gain a trusted, host-selected final argument.
export function conversationStore(store, id) {
  const scoped = new Set(['appendChat', 'readChat', 'clearChat', 'readHeld', 'writeHeld', 'readGraphPlan', 'writeGraphPlan']);
  return new Proxy(store, { get(target, name) {
    const value = target[name];
    if (typeof value !== 'function') return value;
    if (scoped.has(name)) return (...args) => value.call(target, ...args, id);
    return value.bind(target);
  } });
}

// Existing schedulers use actor:project internally. Translate their keys while
// keeping the real project ID intact for canonical graph and media operations.
export function conversationInfrastructure({ gate, busy, user, project, id }) {
  const oldKey = `${user}:${project}`;
  const key = conversationKey(user, project, id);
  const mapKey = value => value === oldKey ? key : value;
  const gateView = new Proxy(gate, { get(target, name) {
    const value = target[name];
    return typeof value === 'function' ? (first, ...rest) => value.call(target, mapKey(first), ...rest) : value;
  } });
  const busyView = new Proxy(busy, { get(target, name) {
    if (['get', 'set', 'has', 'delete'].includes(name)) return (first, ...rest) => target[name](mapKey(first), ...rest);
    const value = Reflect.get(target, name, target);
    return typeof value === 'function' ? value.bind(target) : value;
  } });
  return { key, gate: gateView, busy: busyView };
}

/**
 * The first conversation's settings (EJ 2026-10-25): it has no workspace of its own and works on the project's current one, so the
 * header shows that workspace's output, aspect, look and scope ("Whole story" when it holds every time point). Nothing when unset.
 * The look is the workspace's style node, else the one Story Atom's read names in style_reference (the story's default look, whose
 * style_ref link is the style reference sheet): a sheet approved after the workspace was made still sets the Style pillar.
 */
export async function projectWorkspaceFields(current) {
  const ws = current?.workspace;
  if (!workspaceIdOf(ws)) return {};
  const held = Array.isArray(ws.time_points) ? ws.time_points.length : 0;
  const total = Number(current.time_points) || 0;
  const ref = ws.style_reference ?? {};
  const look = styleNode(ws.media_style) ? ws.media_style : styleNode(ref.media_style) ? ref.media_style : null;
  const sheet = ref.style_ref || ws.style_ref || null;
  return {
    workspace_id: workspaceIdOf(ws),
    output: OUTPUTS.includes(ws.output) ? ws.output : null,
    aspect_ratio: aspectOf(ws),
    media_style: look,
    // A look set from a picture (no look node yet) still reads as set.
    style_label: !look && sheet ? 'From your picture' : null,
    style_ref: sheet,
    style_line: typeof ref.style_line === 'string' && ref.style_line.trim() ? ref.style_line.trim() : null,
    scope_label: held && total ? (held >= total ? 'Whole story' : 'Part of the story') : null,
  };
}

export function createConversationService({ store, workspace, assertProject, currentWorkspace = null, enabled = false, workspaceTtlMs = 30000, now = Date.now }) {
  const legacy = () => ({ id: LEGACY_CONVERSATION_ID, title: 'Original chat', workspace_id: null });
  // The project's current workspace, read for the first conversation's header. The page re-reads the list every 10 s, so a read is
  // kept workspaceTtlMs per person and project; anything that changes the workspace or its look calls forgetWorkspace first.
  const held = new Map();
  const heldKey = (person, project) => person.id + ':' + project;
  async function firstConversation(person, project) {
    if (typeof currentWorkspace !== 'function') return legacy();
    const key = heldKey(person, project);
    let entry = held.get(key);
    if (!entry || entry.until <= now()) {
      // A failed read leaves the first conversation unset and is not kept, so the next list tries again.
      const fields = await projectWorkspaceFields(await currentWorkspace(person, project).catch(() => null));
      entry = { fields, until: Object.keys(fields).length ? now() + workspaceTtlMs : 0 };
      held.set(key, entry);
    }
    return { ...legacy(), ...entry.fields };
  }
  async function resolve(person, project, raw) {
    const id = conversationId(raw);
    if (!enabled) {
      if (id !== LEGACY_CONVERSATION_ID) throw error(503, 'conversations_unavailable');
      return legacy();
    }
    const found = await store.getConversation(person.id, project, id);
    if (!found && id === LEGACY_CONVERSATION_ID) return legacy();
    if (!found) throw error(404, 'conversation_not_found');
    return found;
  }
  async function configure(person, project, id, input) {
    if (!enabled) throw error(503, 'conversations_unavailable');
    const row = await resolve(person, project, id);
    if (row.id === LEGACY_CONVERSATION_ID) throw error(409, 'legacy_workspace_binding_unsupported');
    const { output, aspect_ratio, runtime_seconds, media_style, scope_label, time_points } = input;
    if (row.workspace_id && pillarsChanged(row, input).changed) throw error(409, 'workspace_settings_update_required');
    if (!OUTPUTS.includes(output) || !ASPECTS.includes(aspect_ratio) ||
        (runtime_seconds !== undefined && runtime_seconds !== null && (!Number.isSafeInteger(runtime_seconds) || runtime_seconds <= 0))) {
      throw error(400, 'invalid_workspace_settings');
    }
    const title = formatWorkspaceTitle({ output, aspect_ratio, media_style, scope_label });
    // Story Atom's workspace contract (service/sa/tools.mjs, additionalProperties false): name, output, aspect_ratio, time_points and
    // media_style as a media_style NODE id. It has no conversation_id or runtime_seconds, and returns the workspace's id as `id`.
    // The Studio keeps the conversation link, the runtime and a style label on its own conversation row.
    const createArgs = {
      action: 'create', project_id: project, name: title, output, aspect_ratio,
      ...(styleNode(media_style) ? { media_style } : {}),
      ...(Array.isArray(time_points) && time_points.length ? { time_points } : {}),
    };
    const made = await workspace(person, createArgs);
    const workspace_id = workspaceIdOf(made);
    if (!workspace_id || (row.workspace_id && row.workspace_id !== workspace_id)) throw error(502, 'workspace_create_unverified');
    const readback = await workspace(person, { action: 'read', project_id: project, workspace_id });
    if (workspaceIdOf(readback) !== workspace_id || readback.output !== output || aspectOf(readback) !== aspect_ratio) {
      throw error(502, 'workspace_readback_unverified');
    }
    const conversation = await store.setConversationWorkspace(person.id, project, row.id, {
      workspace_id, title, output: readback.output, aspect_ratio: aspectOf(readback),
      runtime_seconds: runtime_seconds ?? null,
      ...(media_style !== undefined ? { media_style: media_style ?? null } : {}),
      ...(scope_label !== undefined ? { scope_label: scope_label ?? null } : {}),
    });
    return { conversation, workspace: { ...readback, workspace_id, aspect_ratio: aspectOf(readback), ...(runtime_seconds ? { runtime_seconds } : {}) } };
  }
  async function deferOrConfigure(person, project, id, input = {}) {
    if (!enabled) throw error(503, 'conversations_unavailable');
    const row = await resolve(person, project, id);
    // Unbound non-legacy conversation: bind in place on initial intake.
    if (row.id !== LEGACY_CONVERSATION_ID && !row.workspace_id) {
      const bound = await configure(person, project, row.id, input);
      return { ...bound, deferred: false, previous_conversation_id: null, changed_pillars: [] };
    }
    const diff = row.id === LEGACY_CONVERSATION_ID
      ? { changed: true, changedPillars: WORKSPACE_PILLARS.filter(p => input[p === 'scope' ? 'runtime_seconds' : p] !== undefined) }
      : pillarsChanged(row, input);
    if (!diff.changed && row.workspace_id) {
      const readback = await workspace(person, { action: 'read', project_id: project, workspace_id: row.workspace_id });
      return { conversation: row, workspace: readback, deferred: false, unchanged: true, previous_conversation_id: null, changed_pillars: [] };
    }
    // 4-Pillar Deferral: create a brand-new conversation + StoryAtom workspace inheriting unset pillars from current workspace.
    const nextOutput = input.output ?? row.output ?? 'film';
    const nextAspect = input.aspect_ratio ?? (input.output && input.output !== row.output && input.output === 'comic' ? '2:3' : row.aspect_ratio ?? '16:9');
    const inheritRuntime = (!input.output || input.output === row.output) && nextOutput !== 'comic' && row.runtime_seconds;
    const merged = {
      output: nextOutput,
      aspect_ratio: nextAspect,
      ...(input.runtime_seconds !== undefined ? { runtime_seconds: input.runtime_seconds } : inheritRuntime ? { runtime_seconds: row.runtime_seconds } : {}),
      ...(input.media_style !== undefined ? { media_style: input.media_style } : row.media_style ? { media_style: row.media_style } : {}),
      ...(input.scope_label !== undefined ? { scope_label: input.scope_label } : row.scope_label ? { scope_label: row.scope_label } : {}),
      ...(input.time_points !== undefined ? { time_points: input.time_points } : Array.isArray(row.time_points) ? { time_points: row.time_points } : {}),
    };
    const spawned = await store.createConversation(person.id, project, {
      title: formatWorkspaceTitle(merged),
    });
    const configured = await configure(person, project, spawned.id, merged);
    return {
      ...configured,
      deferred: true,
      previous_conversation_id: row.id,
      changed_pillars: diff.changedPillars,
    };
  }
  async function refresh(person, project, id) {
    const row = await resolve(person, project, id);
    if (!row.workspace_id) throw error(409, 'conversation_workspace_missing');
    const readback = await workspace(person, { action: 'read', project_id: project, workspace_id: row.workspace_id });
    if (workspaceIdOf(readback) !== row.workspace_id || !OUTPUTS.includes(readback.output) || !ASPECTS.includes(aspectOf(readback))) throw error(502, 'workspace_readback_unverified');
    // Story Atom's media_style is a node id; the Studio label stays unless the workspace now points at a style node.
    const style = styleNode(readback.media_style) ? readback.media_style : row.media_style ?? null;
    return store.setConversationWorkspace(person.id, project, row.id, {
      workspace_id: row.workspace_id,
      title: formatWorkspaceTitle({ output: readback.output, aspect_ratio: aspectOf(readback), media_style: style, scope_label: row.scope_label }),
      output: readback.output,
      aspect_ratio: aspectOf(readback),
      runtime_seconds: row.runtime_seconds ?? null,
      ...(style !== null || row.media_style !== undefined ? { media_style: style } : {}),
      ...(row.scope_label !== undefined ? { scope_label: row.scope_label } : {}),
    });
  }
  return {
    resolve, configure, deferOrConfigure, refresh, firstConversation,
    forgetWorkspace: (person, project) => { held.delete(heldKey(person, project)); },
    /**
     * The style reference sheet behind a conversation's Style pillar: { media_id, style_line }, both null when none is set. A bound
     * conversation reads its own workspace (Story Atom's style_reference: the style_ref link on its look node); the first one, the project's.
     */
    async styleReference(person, project, raw) {
      const row = await resolve(person, project, raw);
      if (row.id === LEGACY_CONVERSATION_ID || !row.workspace_id) {
        const first = await firstConversation(person, project);
        return { media_id: first.style_ref ?? null, style_line: first.style_line ?? null };
      }
      const ref = (await workspace(person, { action: 'read', project_id: project, workspace_id: row.workspace_id }))?.style_reference ?? {};
      return { media_id: ref.style_ref || null, style_line: typeof ref.style_line === 'string' && ref.style_line.trim() ? ref.style_line.trim() : null };
    },
    async list(person, project) {
      // Without the conversation migration the first conversation is the only one, and its header still shows the project's workspace.
      if (!enabled) return { conversations: [await firstConversation(person, project)], default_conversation_id: LEGACY_CONVERSATION_ID, available: false };
      await assertProject(person, project);
      const rows = await store.listConversations(person.id, project);
      // Auto-continue: the conversation the person used last (its updated_at moves on every stored message).
      const recent = rows.filter(row => row.id !== LEGACY_CONVERSATION_ID)
        .sort((a, b) => String(b.updated_at ?? b.created_at ?? '').localeCompare(String(a.updated_at ?? a.created_at ?? '')));
      const activeWorkspaceConv = recent[0];
      if (!rows.some(row => row.id === LEGACY_CONVERSATION_ID)) rows.unshift(legacy());
      // The first conversation shows the project's current workspace (read only; a failed read leaves it unset).
      const first = rows.findIndex(row => row.id === LEGACY_CONVERSATION_ID);
      if (first >= 0 && typeof currentWorkspace === 'function') {
        const { id: _id, title: _title, ...fields } = await firstConversation(person, project);
        rows[first] = { ...rows[first], ...fields };
      }
      return {
        conversations: rows,
        default_conversation_id: activeWorkspaceConv ? activeWorkspaceConv.id : LEGACY_CONVERSATION_ID,
        last_workspace_conversation_id: activeWorkspaceConv?.id ?? null,
        available: true,
      };
    },
    async create(person, project, input = {}) {
      if (!enabled) throw error(503, 'conversations_unavailable');
      await assertProject(person, project);
      const row = await store.createConversation(person.id, project);
      if (input.output === undefined && input.aspect_ratio === undefined && input.runtime_seconds === undefined && input.media_style === undefined) {
        return { conversation: row };
      }
      return configure(person, project, row.id, input);
    },
  };
}
