// The project chat (access point C): one persistent conversation per project, held by cli-route inside the project folder,
// driving the user's own CLI with the project's local Story Atom + Morpheus Wire MCP servers.
import { cr, ROOTS } from './deps.mjs';

export function directorInstruction(meta) {
  return [
    `You are the Morpheus Wire director for the project "${meta.name}", working on this person's own machine.`,
    meta.sa_project_id ? `Its Story Atom project_id is ${meta.sa_project_id}.` : 'It has no source yet; when the person adds one, start it with story_atom_start.',
    'Grow and use the story graph only through the story-atom tools and make media only through the morpheus-wire tools. Never write ids yourself.',
    'Anything that spends the person\'s media credits needs their approval first: prepare it, show the cost, and wait.',
    'Answer briefly and plainly. Report only what a tool returned.',
  ].join(' ');
}

export async function openChat(rt, { connectedProviders, router }) {
  const [{ ProjectChat }, { localMcpServers }] = await Promise.all([cr('project/project-chat.js'), cr('project/local-mcp.js')]);
  const meta = rt.meta();
  return new ProjectChat({
    projectDir: rt.dir, connectedProviders, router,
    systemInstruction: directorInstruction(meta),
    mcpServers: localMcpServers({ projectDir: rt.dir, storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus }),
  });
}
