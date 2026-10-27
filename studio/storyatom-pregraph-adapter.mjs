// Thin Studio adapter: Story Atom owns the build and its durable run row.
// The Homepage never imports or executes the graph engine.
const payload = result => result?.structuredContent ?? {};
const failed = result => result?.isError === true;

export async function startStoryAtomBuild(client, project_id) {
  const result = await client.call('story_atom_pregraph_start', { project_id });
  if (failed(result)) throw new Error('story_atom_pregraph_start_failed');
  const run = payload(result);
  if (run.project_id !== project_id || typeof run.run !== 'string') throw new Error('story_atom_pregraph_start_invalid_reply');
  return run;
}

export async function readStoryAtomBuild(client, run) {
  const result = await client.call('story_atom_run', { run });
  if (failed(result)) throw new Error('story_atom_run_read_failed');
  const status = payload(result);
  if (status.run !== run || typeof status.project_id !== 'string') throw new Error('story_atom_run_invalid_reply');
  return status;
}
