// The project chat (access point C): one persistent conversation per project, held by cli-route inside the project folder,
// driving the user's own CLI with the project's local Story Atom + Morpheus Wire MCP servers.
import path from 'node:path';
import { cr, ROOTS } from './deps.mjs';

/** One factual sentence: the project's song/clip files with the engine URL Morpheus Wire's import_audio can fetch (loopback only). */
function sourceMediaSentence(meta, { enginePort, projectId }) {
  const files = (meta.sources || []).filter(s => s.media).map(s => String(s.file).split(/[\\/]/).pop());
  if (!files.length || !enginePort || !projectId) return null;
  const list = files.map(f => `${f} -> http://127.0.0.1:${enginePort}/api/projects/${projectId}/file/source/${encodeURIComponent(f)}`).join('; ');
  return `The project has these audio/video source files with their engine URLs: ${list}. To use a song as A1, import it with import_audio using that URL as file.download_url (mime_type audio/mpeg for an mp3) and then call set_master_audio.`;
}

export function directorInstruction(meta, ctx = {}) {
  return [
    `You are the Morpheus Wire director for the project "${meta.name}", working on this person's own machine.`,
    meta.sa_project_id ? `Its Story Atom project_id is ${meta.sa_project_id}.` : 'It has no source yet; when the person adds one, start it with story_atom_start.',
    sourceMediaSentence(meta, ctx),
    'Grow and use the story graph only through the story-atom tools and make media only through the morpheus-wire tools. Never write ids yourself.',
    'Anything that spends the person\'s media credits needs their approval first: prepare it, show the cost, and wait.',
    'Answer briefly and plainly. Report only what a tool returned.',
  ].filter(Boolean).join(' ');
}

export async function openChat(rt, { connectedProviders, router, enginePort }) {
  const [{ ProjectChat }, { localMcpServers }] = await Promise.all([cr('project/project-chat.js'), cr('project/local-mcp.js')]);
  const meta = rt.meta();
  return new ProjectChat({
    projectDir: rt.dir, connectedProviders, router,
    mcpOnly: true, // the chat agent gets only the project MCP tools: no shell/file/web, so it cannot approve a wave itself
    systemInstruction: directorInstruction(meta, { enginePort, projectId: path.basename(rt.dir) }),
    mcpServers: localMcpServers({ projectDir: rt.dir, storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus }),
  });
}
