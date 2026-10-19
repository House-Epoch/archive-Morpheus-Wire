// Additive workspace persistence facade. Compose around the timeline-aware storage facade.
import { createStorage, submissionHash } from './storage.mjs';
import { issueWorkspaceForm, compileWorkspaceForm } from './workspace_forms.mjs';
import { reinforceResponse } from './pipeline.mjs';

const fail = code => { throw Object.assign(new Error(code), { code }); };
const identifier = (value, prefix) => {
  if (typeof value !== 'string' || !/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value) || !value.startsWith(prefix + '_')) fail('INVALID_CANONICAL_IDENTIFIER');
  return value;
};

export function createWorkspaceStorage({ rpc, storage = createStorage({ rpc }) }) {
  const scope = args => ({ p_owner: identifier(args.owner_user_id, 'user'), p_project: identifier(args.project_id, 'project') });
  const workspaceScope = args => ({ ...scope(args), p_workspace: identifier(args.workspace_id, 'workspace') });
  const accepted = result => { if (result?.rejected) fail(result.rejected); return result; };
  return Object.freeze({ ...storage,
    openRun: args => rpc('sa_open_workspace_run', { ...scope(args), p_run: identifier(args.run_id, 'run'), p_name: args.name,
      p_pipeline_kind: args.pipeline_kind || 'initial_source', p_workspace: args.workspace_id ? identifier(args.workspace_id, 'workspace') : null }),
    readWorkspace: args => rpc('sa_read_workspace', workspaceScope(args)),
    listWorkspaces: args => rpc('sa_list_workspaces', scope(args)),
    readStyleLibrary: args => rpc('sa_read_style_library', scope(args)),
    readWorkspaceMediaContext: async args => accepted(await rpc('sa_read_workspace_generation_context', workspaceScope(args))),
    readWorkspaceForm: args => rpc('sa_read_workspace_form', { ...scope(args), p_form: identifier(args.form_id, 'form_workspace') }),
    issueWorkspaceForm: args => rpc('sa_issue_workspace_form', { ...scope(args), p_form: args.form }),
    commitWorkspaceForm: args => rpc('sa_commit_workspace_form', { ...scope(args), p_form: identifier(args.form_id, 'form_workspace'),
      p_hash: submissionHash(args.answer), p_change: args.change, p_flags: args.change.flags || [] }),
  });
}

export function createWorkspaceService({ storage, listCoreImages }) {
  const images = listCoreImages || storage.listCoreImages;
  if (!storage.readWorkspace) fail('WORKSPACE_STORAGE_NOT_CONFIGURED');
  const styleImagesReady = typeof images === 'function';
  const flag = async (scope, code, form_id, target) => {
    const item = { id: 'flag_workspace_' + form_id + '_' + code.toLowerCase(), source: 'system', kind: 'workspace_failure', target: target || scope.project_id, message: code };
    await storage.raiseFlag({ ...scope, flag: item }); return reinforceResponse({ rejected: code, flags: [item] });
  };
  return Object.freeze({
    capabilities: Object.freeze({ style_images_ready: styleImagesReady }),
    async issue(scope, workspace_id) {
      const [graph, library, media, workspace] = await Promise.all([storage.readGraph(scope), storage.readStyleLibrary(scope), styleImagesReady ? images(scope) : [],
        workspace_id ? storage.readWorkspace({ ...scope, workspace_id }) : null]);
      // Until the media adapter is mounted, never erase persisted pointers through an empty choice list.
      if (!styleImagesReady && (workspace?.style_ref?.length || library.default_style?.style_ref?.length || library.styles.some(style => style.style_ref.length))) fail('STYLE_MEDIA_NOT_CONFIGURED');
      const epoch = Date.now();
      for (let sequence = 1; ; sequence++) {
        const form = issueWorkspaceForm({ form_id: 'form_workspace_' + epoch + '_' + String(sequence).padStart(4, '0'), graph, workspace,
          default_style: library.default_style, library: library.styles, media });
        try { await storage.issueWorkspaceForm({ ...scope, form }); return reinforceResponse({ form,
          instructions: "OPENING A WORKSPACE — three answers, code does the rest: 1 what is the output? 2 which moments? 3 media style + style reference (pick from the project's STYLE LIBRARY of every style already used, or run the media style trial for a new one)." }); }
        catch (error) { if ((error.code || error.message) !== 'WORKSPACE_FORM_ALREADY_EXISTS') throw error; }
      }
    },
    async submit(scope, answer) {
      const form_id = identifier(answer?.form_id, 'form_workspace');
      const receipt = await storage.readWorkspaceForm({ ...scope, form_id });
      if (receipt.result) {
        if (receipt.submitted_hash === submissionHash(answer)) return reinforceResponse({ ...receipt.result, replayed: true });
        return flag(scope, 'SUBMISSION_CONFLICT', form_id, receipt.workspace_id);
      }
      const change = compileWorkspaceForm(receipt.form, answer);
      if (!change.accepted) {
        for (const item of change.flags) await storage.raiseFlag({ ...scope, flag: { ...item, target: receipt.workspace_id || scope.project_id } });
        return reinforceResponse({ rejected: 'WORKSPACE_FORM_REJECTED', flags: change.flags });
      }
      return reinforceResponse(await storage.commitWorkspaceForm({ ...scope, form_id, answer, change }));
    },
  });
}
