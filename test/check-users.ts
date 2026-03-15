import 'dotenv/config';
import { db } from '../src/db/index.js';
import { users } from '../src/db/schema.js';

async function main() {
  const u = await db.select().from(users).limit(3);
  console.log(u.map(x => ({ id: x.id, email: x.email })));
  process.exit();
}
main();
