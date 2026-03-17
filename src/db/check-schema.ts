import 'dotenv/config';
import postgres from 'postgres';

async function main() {
  const sql = postgres(process.env.DATABASE_URL!, { max: 1 });

  const tables = await sql`
    SELECT tablename FROM pg_tables
    WHERE schemaname = 'public'
    ORDER BY tablename
  `;
  console.log('Tables:', tables.map((r: any) => r.tablename));

  const enums = await sql`
    SELECT typname FROM pg_type
    WHERE typtype = 'e' AND typnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'public')
    ORDER BY typname
  `;
  console.log('Enums:', enums.map((r: any) => r.typname));

  const cols = await sql`
    SELECT table_name, column_name
    FROM information_schema.columns
    WHERE table_schema = 'public'
    AND table_name IN ('entities', 'frame_components', 'narrative_threads', 'projects')
    AND column_name IN ('voice_description', 'eleven_labs_voice_id', 'speaker_entity_id', 'narrative_type', 'is_main_plot', 'media_style')
    ORDER BY table_name, column_name
  `;
  console.log('Key columns:', cols);

  await sql.end();
}

main().catch(e => { console.error(e.message); process.exit(1); });
