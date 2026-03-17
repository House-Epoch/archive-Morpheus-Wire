import 'dotenv/config'
import postgres from 'postgres'

async function main() {
  const sql = postgres(process.env.DATABASE_URL!, { max: 1 })

  const applied = [
    { hash: 'cb2a8cbb777c6efcc33673e7aaf8fe73fdb696640a7f680a821999ac9ec9b0d3', when: 1773550006400 },
    { hash: '9b5df050792d817dc16d2e66cb1aa65d9a3f4dd7e8c2aa1c82f0d74feb925eb6', when: 1773557692119 },
    { hash: '7a73985cd2f614199b22a92cff3265d3a58bed6977ef163d733ae07f79307b72', when: 1773566720324 },
    { hash: 'c73a15e83ad10e20e58c5848fec6937b5a02f04e231423c80519dfa0e78b74ec', when: 1773574524785 },
  ]

  for (const m of applied) {
    await sql`INSERT INTO drizzle.__drizzle_migrations (hash, created_at) VALUES (${m.hash}, ${m.when}) ON CONFLICT DO NOTHING`
    console.log('seeded:', m.hash.slice(0, 12) + '...')
  }

  const rows = await sql`SELECT hash, created_at FROM drizzle.__drizzle_migrations ORDER BY created_at`
  console.log('tracking table now has', rows.length, 'entries')
  await sql.end()
}

main().catch((err) => { console.error(err); process.exit(1) })
