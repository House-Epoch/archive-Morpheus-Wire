import 'dotenv/config';
import postgres from 'postgres';

async function main() {
  const sql = postgres(process.env.DATABASE_URL!);
  await sql`ALTER TABLE thread_points ALTER COLUMN position SET DATA TYPE real`;
  console.log('Done: position column changed to real');
  await sql.end();
  process.exit(0);
}
main();
