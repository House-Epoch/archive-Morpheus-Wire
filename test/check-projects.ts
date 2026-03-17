import 'dotenv/config';
import { db } from '../src/db/index.js';
import { projects, sources, users } from '../src/db/schema.js';

async function main() {
  const allUsers = await db.select().from(users);
  console.log('Users:', allUsers.length);
  allUsers.forEach(u => console.log('  ', u.id, u.email, u.name));

  const allProjects = await db.select().from(projects);
  console.log('\nProjects:', allProjects.length);
  allProjects.forEach(p => console.log('  ', p.id, p.name, 'userId:', p.userId, 'status:', p.status));

  const allSources = await db.select().from(sources);
  console.log('\nSources:', allSources.length);
  allSources.forEach(s => console.log('  ', s.id, s.name, 'projectId:', s.projectId));

  process.exit();
}
main().catch(e => { console.error(e); process.exit(1); });
