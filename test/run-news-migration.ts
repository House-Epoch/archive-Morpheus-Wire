import 'dotenv/config';
import postgres from 'postgres';

async function main() {
  const sql = postgres(process.env.DATABASE_URL!);

  await sql`
    CREATE TABLE IF NOT EXISTS news_posts (
      id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      title       varchar(255) NOT NULL,
      version     varchar(20),
      category    varchar(50)  NOT NULL DEFAULT 'update',
      body        text         NOT NULL,
      tags        text,
      pinned      boolean      NOT NULL DEFAULT false,
      created_at  timestamptz  NOT NULL DEFAULT now()
    )
  `;
  console.log('Created news_posts');

  await sql`
    CREATE TABLE IF NOT EXISTS news_reads (
      id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id  uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      post_id  uuid NOT NULL REFERENCES news_posts(id) ON DELETE CASCADE,
      read_at  timestamptz NOT NULL DEFAULT now()
    )
  `;
  console.log('Created news_reads');

  await sql.end();
  console.log('Migration complete');
  process.exit(0);
}

main();
