import postgres from 'postgres';

const sql = postgres(process.env.DATABASE_URL!);

async function run() {
  try {
    await sql`ALTER TABLE "points" ADD COLUMN IF NOT EXISTS "start_ordinal" integer`;
    await sql`ALTER TABLE "points" ADD COLUMN IF NOT EXISTS "end_ordinal" integer`;
    console.log('Migration 0012 applied: start_ordinal + end_ordinal added to points');
  } catch(e: any) {
    console.error('Error:', e.message);
  } finally {
    await sql.end();
  }
}

run();
