import 'dotenv/config';
import postgres from 'postgres';

// Targeted application of missing schema from 0004 and full 0005
// Some parts of 0004 were already applied manually — this script is idempotent

async function main() {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) throw new Error('DATABASE_URL not set');

  const sql = postgres(connectionString, { max: 1 });

  // --- 0004 remaining pieces ---

  console.log('[0004] Applying remaining statements...');

  await sql.unsafe(`
    CREATE TABLE IF NOT EXISTS "point_entity_presence" (
      "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
      "point_id" uuid NOT NULL,
      "entity_id" uuid NOT NULL,
      "entity_type" "entity_type" NOT NULL,
      "role" varchar(255),
      "created_at" timestamp with time zone DEFAULT now() NOT NULL,
      CONSTRAINT "point_entity_presence_unique" UNIQUE("point_id","entity_id")
    )
  `);
  console.log('  created point_entity_presence');

  await sql.unsafe(`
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
  `);
  console.log('  created reference_images');

  // Add columns if missing
  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='frame_components' AND column_name='speaker_entity_id'
      ) THEN
        ALTER TABLE "frame_components" ADD COLUMN "speaker_entity_id" uuid;
      END IF;
    END $$
  `);
  console.log('  frame_components.speaker_entity_id ensured');

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='narrative_threads' AND column_name='narrative_type'
      ) THEN
        ALTER TABLE "narrative_threads" ADD COLUMN "narrative_type" varchar(64);
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='narrative_threads' AND column_name='is_main_plot'
      ) THEN
        ALTER TABLE "narrative_threads" ADD COLUMN "is_main_plot" boolean DEFAULT false;
      END IF;
    END $$
  `);
  console.log('  narrative_threads columns ensured');

  // FKs — use IF NOT EXISTS via DO blocks
  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='point_entity_presence_point_id_points_id_fk'
      ) THEN
        ALTER TABLE "point_entity_presence" ADD CONSTRAINT "point_entity_presence_point_id_points_id_fk"
          FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='point_entity_presence_entity_id_entities_id_fk'
      ) THEN
        ALTER TABLE "point_entity_presence" ADD CONSTRAINT "point_entity_presence_entity_id_entities_id_fk"
          FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='reference_images_source_id_sources_id_fk'
      ) THEN
        ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_source_id_sources_id_fk"
          FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='reference_images_entity_id_entities_id_fk'
      ) THEN
        ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_entity_id_entities_id_fk"
          FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='reference_images_point_id_points_id_fk'
      ) THEN
        ALTER TABLE "reference_images" ADD CONSTRAINT "reference_images_point_id_points_id_fk"
          FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE set null ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='frame_components_speaker_entity_id_entities_id_fk'
      ) THEN
        ALTER TABLE "frame_components" ADD CONSTRAINT "frame_components_speaker_entity_id_entities_id_fk"
          FOREIGN KEY ("speaker_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;
      END IF;
    END $$
  `);
  console.log('  FKs ensured');

  // Record 0004 in migrations table if not already there
  const existing4 = await sql`
    SELECT id FROM drizzle.__drizzle_migrations WHERE created_at = '1773688583507'
  `;
  if (existing4.length === 0) {
    await sql`
      INSERT INTO drizzle.__drizzle_migrations (hash, created_at)
      VALUES ('0004_broad_northstar_manual_applied', '1773688583507')
    `;
    console.log('  recorded 0004 in migration table');
  } else {
    console.log('  0004 already recorded');
  }

  // --- 0005 ---

  console.log('[0005] Applying...');

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'dialogue_audio_status' AND typnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'public')) THEN
        CREATE TYPE "public"."dialogue_audio_status" AS ENUM('pending', 'generating', 'complete', 'error');
      END IF;
    END $$
  `);
  console.log('  dialogue_audio_status enum ensured');

  await sql.unsafe(`
    CREATE TABLE IF NOT EXISTS "dialogue_audio" (
      "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
      "frame_component_id" uuid NOT NULL,
      "entity_id" uuid NOT NULL,
      "audio_url" text,
      "status" "dialogue_audio_status" DEFAULT 'pending' NOT NULL,
      "eleven_labs_request_id" varchar(255),
      "created_at" timestamp with time zone DEFAULT now() NOT NULL
    )
  `);
  console.log('  created dialogue_audio');

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='entities' AND column_name='voice_description'
      ) THEN
        ALTER TABLE "entities" ADD COLUMN "voice_description" text;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='entities' AND column_name='eleven_labs_voice_id'
      ) THEN
        ALTER TABLE "entities" ADD COLUMN "eleven_labs_voice_id" varchar(255);
      END IF;
    END $$
  `);
  console.log('  entities voice columns ensured');

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='dialogue_audio_frame_component_id_frame_components_id_fk'
      ) THEN
        ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_frame_component_id_frame_components_id_fk"
          FOREIGN KEY ("frame_component_id") REFERENCES "public"."frame_components"("id") ON DELETE cascade ON UPDATE no action;
      END IF;
    END $$
  `);

  await sql.unsafe(`
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name='dialogue_audio_entity_id_entities_id_fk'
      ) THEN
        ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_entity_id_entities_id_fk"
          FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
      END IF;
    END $$
  `);
  console.log('  FKs ensured');

  // Record 0005
  const existing5 = await sql`
    SELECT id FROM drizzle.__drizzle_migrations WHERE created_at = '1773692940472'
  `;
  if (existing5.length === 0) {
    await sql`
      INSERT INTO drizzle.__drizzle_migrations (hash, created_at)
      VALUES ('0005_young_franklin_richards_manual_applied', '1773692940472')
    `;
    console.log('  recorded 0005 in migration table');
  } else {
    console.log('  0005 already recorded');
  }

  await sql.end();
  console.log('\nDone — schema up to date.');
}

main().catch((e) => {
  console.error('Migration failed:', e.message);
  process.exit(1);
});
