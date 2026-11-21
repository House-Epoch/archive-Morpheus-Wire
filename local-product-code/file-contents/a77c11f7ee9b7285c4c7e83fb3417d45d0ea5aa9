// Shared fixture: a project with N time points in an in-memory store.
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

export async function projectWithTimePoints(n = 6, store = createMemoryStore()) {
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie' });
  for (let i = 1; i <= n; i++)
    await store.insert('sa_time_points', { project_id: project.id, id: timePointId(i), order: i, text: `words of moment ${i}`, source_span: {} });
  return { store, user, project, project_id: project.id };
}
