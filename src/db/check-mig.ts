import 'dotenv/config';
import postgres from 'postgres';

async function main() {
  const sql = postgres(process.env.DATABASE_URL!, { max: 1 });
  try {
    const rows = await sql`SELECT * FROM drizzle.__drizzle_migrations ORDER BY id`;
    console.log(JSON.stringify(rows, null, 2));
  } catch (e: any) {
    console.error('Error:', e.message);
  }
  await sql.end();
}

main().then(() => process.exit(0));
