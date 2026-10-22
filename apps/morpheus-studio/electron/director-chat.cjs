// Director chat channels shared by the Electron main process and the Vite
// local-dev bridge. Every call goes through `cli.morpheus_cli chat`, which owns
// the transcript, the DropBox and the CLI turn.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { runJsonProcess } = require('./local-projects.cjs');

const MAX_UPLOAD_BYTES = 256 * 1024 * 1024;

function createDirectorChat({ python, cwd, database, verifyProjectPath, timeoutSeconds = () => 600 }) {
  const chat = (args, options = {}) =>
    runJsonProcess(python(), ['-B', '-m', 'cli.morpheus_cli', 'chat', ...args], {
      cwd,
      env: database ? { MORPHEUS_LOCAL_WORKSPACE_DB: database, ...(options.env || {}) } : options.env,
      ...options,
    });

  async function attach(projectDir, files) {
    if (!Array.isArray(files) || files.length < 1 || files.length > 20 ||
        files.some(file => typeof file !== 'string' || !path.isAbsolute(file) || !fs.existsSync(file))) {
      throw new Error('Add up to 20 files from this computer.');
    }
    return chat(['attach', await verifyProjectPath(projectDir), ...files], { timeoutMs: 120000 });
  }

  return {
    models: () => chat(['models']),
    history: async projectDir => chat(['history', await verifyProjectPath(projectDir)], { maxStdoutBytes: 32 * 1024 * 1024 }),
    async open({ projectDir, provider = '', model = '', effort = '' }) {
      const seconds = Math.max(60, Math.min(1800, Number(timeoutSeconds()) || 600));
      return chat(['open', await verifyProjectPath(projectDir), '--provider', String(provider),
        '--model', String(model), '--effort', String(effort), '--timeout', String(seconds)],
      { timeoutMs: (seconds + 30) * 1000, maxStdoutBytes: 32 * 1024 * 1024 });
    },
    attach,
    // Files without a disk path (browser drops, pasted images) arrive as base64.
    async upload(projectDir, items) {
      if (!Array.isArray(items) || items.length < 1 || items.length > 20) throw new Error('Add up to 20 files.');
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-drop-'));
      try {
        const files = items.map(item => {
          const name = path.basename(String(item?.name || 'file')).replace(/[^\w.\- ]+/g, '_').slice(0, 120) || 'file';
          const data = Buffer.from(String(item?.data || ''), 'base64');
          if (!data.length || data.length > MAX_UPLOAD_BYTES) throw new Error(`${name} is empty or larger than 256 MB.`);
          // One folder per file keeps the creator's file name intact.
          const slot = path.join(dir, randomUUID().slice(0, 8));
          fs.mkdirSync(slot);
          const file = path.join(slot, name);
          fs.writeFileSync(file, data);
          return file;
        });
        return await attach(projectDir, files);
      } finally {
        fs.rmSync(dir, { recursive: true, force: true });
      }
    },
    cover: async (projectDir, relativePath) => chat(['cover', await verifyProjectPath(projectDir), String(relativePath || '')]),
    // What the next `cover` stage renders: the creator's words, and whether the story's plates go in.
    coverRequest: async (projectDir, { prompt = '', useIngredients = true } = {}) =>
      chat(['cover-request', await verifyProjectPath(projectDir)],
        { input: JSON.stringify({ prompt: String(prompt || '').slice(0, 2000), use_ingredients: useIngredients !== false }) }),
    record: async ({ projectDir, content, role = 'activity', stage = '' }) =>
      chat(['record', await verifyProjectPath(projectDir), '--role', role === 'error' ? 'error' : 'activity',
        '--content', String(content || '').slice(0, 2000), '--stage', String(stage || '').slice(0, 40)]),
    async send({ projectDir, provider, model = '', effort = '', text = '', attachments = [], targets = [], continue: resume = false }) {
      const seconds = Math.max(60, Math.min(1800, Number(timeoutSeconds()) || 600));
      return chat(['send', await verifyProjectPath(projectDir), '--provider', String(provider),
        '--model', String(model), '--effort', String(effort), '--timeout', String(seconds)],
      { input: JSON.stringify({ text, attachments, targets, continue: resume === true }), timeoutMs: (seconds + 30) * 1000 });
    },
  };
}

module.exports = { createDirectorChat };
