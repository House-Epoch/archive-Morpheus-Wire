import 'dotenv/config'
import postgres from 'postgres'

async function main() {
  const sql = postgres(process.env.DATABASE_URL!, { max: 1 })

  console.log('Step 1: Seeding 0004 hash into migration tracking table...')
  await sql`
    INSERT INTO drizzle.__drizzle_migrations (hash, created_at)
    VALUES ('e8683f1bb999933a65b400d1ff6cfcc5abf7433247b07c23fd62fdd40a436d93', 1773688583507)
    ON CONFLICT DO NOTHING
  `
  console.log('  seeded: e8683f1bb999...')

  console.log('Step 2: Applying missing parts of 0004...')

  await sql`
    DO $$ BEGIN
      CREATE TYPE "public"."reference_image_context" AS ENUM('entity_portrait', 'scene_frame', 'standalone');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  console.log('  created ENUM: reference_image_context')

  await sql`
    CREATE TABLE IF NOT EXISTS "point_entity_presence" (
      "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
      "point_id" uuid NOT NULL,
      "entity_id" uuid NOT NULL,
      "entity_type" "entity_type" NOT NULL,
      "role" varchar(255),
      "created_at" timestamp with time zone DEFAULT now() NOT NULL,
      CONSTRAINT "point_entity_presence_unique" UNIQUE("point_id","entity_id")
    )
  `
  console.log('  created table: point_entity_presence')

  await sql`
    CREATE TABLE IF NOT EXISTS "reference_images" (
      "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
      "source_id" uuid NOT NULL,
      "entity_id" uuid,
      "point_id" uuid,
      "image_url" text NOT NULL,
      "context" "reference_image_context" NOT NULL,
      "prompt" text,
      "model_id" varchar(255),
      "generation_params" jsonb,
      "is_ready" boolean DEFAULT false NOT NULL,
      "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
  `
  console.log('  created table: reference_images')

  // ALTER TABLE statements — use DO blocks to handle "column already exists" gracefully
  await sql`
    DO $$ BEGIN
      ALTER TABLE "frame_components" ADD COLUMN "speaker_entity_id" uuid;
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered frame_components: speaker_entity_id')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "narrative_threads" ADD COLUMN "narrative_type" varchar(64);
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered narrative_threads: narrative_type')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "narrative_threads" ADD COLUMN "is_main_plot" boolean DEFAULT false;
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered narrative_threads: is_main_plot')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "projects" ADD COLUMN "media_style" varchar(50) DEFAULT 'live_action';
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered projects: media_style')

  // Foreign keys — ignore if already exists
  await sql`
    DO $$ BEGIN
      ALTER TABLE "point_entity_presence" ADD CONSTRAINT "point_entity_presence_point_id_points_id_fk"
        FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "point_entity_presence" ADD CONSTRAINT "point_entity_presence_entity_id_entities_id_fk"
        FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_source_id_sources_id_fk"
        FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_entity_id_entities_id_fk"
        FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_point_id_points_id_fk"
        FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE set null ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "frame_components" ADD CONSTRAINT "frame_components_speaker_entity_id_entities_id_fk"
        FOREIGN KEY ("speaker_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  console.log('  foreign keys applied for 0004')

  console.log('Step 3: Applying 0005...')

  await sql`
    DO $$ BEGIN
      CREATE TYPE "public"."dialogue_audio_status" AS ENUM('pending', 'generating', 'complete', 'error');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  console.log('  created ENUM: dialogue_audio_status')

  await sql`
    CREATE TABLE IF NOT EXISTS "dialogue_audio" (
      "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
      "frame_component_id" uuid NOT NULL,
      "entity_id" uuid NOT NULL,
      "audio_url" text,
      "status" "dialogue_audio_status" DEFAULT 'pending' NOT NULL,
      "eleven_labs_request_id" varchar(255),
      "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
  `
  console.log('  created table: dialogue_audio')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "entities" ADD COLUMN "voice_description" text;
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered entities: voice_description')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "entities" ADD COLUMN "eleven_labs_voice_id" varchar(255);
    EXCEPTION WHEN duplicate_column THEN NULL; END $$
  `
  console.log('  altered entities: eleven_labs_voice_id')

  await sql`
    DO $$ BEGIN
      ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_frame_component_id_frame_components_id_fk"
        FOREIGN KEY ("frame_component_id") REFERENCES "public"."frame_components"("id") ON DELETE cascade ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  await sql`
    DO $$ BEGIN
      ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_entity_id_entities_id_fk"
        FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$
  `
  console.log('  foreign keys applied for 0005')

  console.log('Step 4: Seeding 0005 hash into migration tracking table...')
  await sql`
    INSERT INTO drizzle.__drizzle_migrations (hash, created_at)
    VALUES ('501fbf67ce01cd4fae3823059a6bb671ef83b94ffd2f6d78faab5718cc7525c4', 1773692940472)
    ON CONFLICT DO NOTHING
  `
  console.log('  seeded: 501fbf67ce01...')

  const rows = await sql`SELECT hash, created_at FROM drizzle.__drizzle_migrations ORDER BY created_at`
  console.log('\nMigration tracking table now has', rows.length, 'entries:')
  for (const r of rows) {
    console.log(' ', r.hash.slice(0, 16) + '...', '—', r.created_at)
  }

  await sql.end()
  console.log('\nDone.')
}

main().catch((err) => { console.error(err); process.exit(1) })
