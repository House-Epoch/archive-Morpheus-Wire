import {
  pgTable,
  uuid,
  varchar,
  text,
  timestamp,
  integer,
  real,
  boolean,
  jsonb,
  pgEnum,
} from 'drizzle-orm/pg-core';
import { relations } from 'drizzle-orm';

// --- Enums ---

export const projectStatusEnum = pgEnum('project_status', [
  'bootstrap',
  'active',
  'archived',
]);

export const sourceFormatEnum = pgEnum('source_format', [
  'screenplay',
  'markdown_script',
  'prose',
  'document',
  'lore',
]);

export const entityTypeEnum = pgEnum('entity_type', [
  'character',
  'location',
  'faction',
  'prop',
  'world',
]);

// pointClass: 'coarse' = CP3/CP2/CP1 (series/season/episode), 'grain' = GP1/GP2/GP3 (scene/beat/frame)
export const pointClassEnum = pgEnum('point_class', ['coarse', 'grain']);

// GP3 (frame) component types: dialogue, action, signals (visual + narration unified)
export const frameComponentTypeEnum = pgEnum('frame_component_type', [
  'dialogue',
  'action',
  'signals',
]);

export const jobStatusEnum = pgEnum('job_status', [
  'pending',
  'running',
  'completed',
  'failed',
  'awaiting_confirmation',
]);

export const imageTypeEnum = pgEnum('image_type', ['profile', 'reference']);

// --- Tables ---

export const users = pgTable('users', {
  id: uuid('id').primaryKey().defaultRandom(),
  email: varchar('email', { length: 255 }).notNull().unique(),
  passwordHash: text('password_hash').notNull(),
  name: varchar('name', { length: 255 }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const projects = pgTable('projects', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id')
    .notNull()
    .references(() => users.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  description: text('description'),
  // projectType drives CP3/CP2/CP1 labels: series→Series/Season/Episode, feature→Feature/Act/Sequence, book→Book/Chapter/Panel
  projectType: varchar('project_type', { length: 50 }).notNull().default('series'),
  status: projectStatusEnum('status').notNull().default('bootstrap'),
  mediaStyle: varchar('media_style', { length: 50 }).default('live_action'),
  coverImageUrl: text('cover_image_url'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

export const sources = pgTable('sources', {
  id: uuid('id').primaryKey().defaultRandom(),
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  filePath: text('file_path'),
  format: sourceFormatEnum('format').notNull(),
  rawText: text('raw_text'),
  tokenCount: integer('token_count'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

export const sourceVersions = pgTable('source_versions', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  versionNumber: integer('version_number').notNull(),
  content: text('content').notNull(),
  diff: text('diff'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const worldContext = pgTable('world_context', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  era: text('era'),
  culture: text('culture'),
  clothingNorms: text('clothing_norms'),
  architectureStyle: text('architecture_style'),
  colorPalette: text('color_palette'),
  lightingStyle: text('lighting_style'),
  mood: text('mood'),
  technologyLevel: text('technology_level'),
  technologyItems: text('technology_items'),
  infrastructure: text('infrastructure'),
  biome: text('biome'),
  climate: text('climate'),
  floraDesc: text('flora_desc'),
  naturalMood: text('natural_mood'),
  timeDistribution: jsonb('time_distribution'),
  rawJson: jsonb('raw_json'),
});

export const entities = pgTable('entities', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  entityType: entityTypeEnum('entity_type').notNull(),
  mentionCount: integer('mention_count').default(0),
  confidence: real('confidence'),
  isNoise: boolean('is_noise').default(false),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const entityFields = pgTable('entity_fields', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  fieldName: varchar('field_name', { length: 255 }).notNull(),
  fieldValue: text('field_value'),
});

export const entityEvidence = pgTable('entity_evidence', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  sceneNumber: integer('scene_number'),
  mentionText: text('mention_text'),
  contextWindow: text('context_window'),
});

export const entityGlyphs = pgTable('entity_glyphs', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  glyphId: varchar('glyph_id', { length: 255 }),
  glyphDomain: varchar('glyph_domain', { length: 255 }),
  sourceField: varchar('source_field', { length: 255 }),
});

export const entityAliases = pgTable('entity_aliases', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  aliasName: varchar('alias_name', { length: 255 }).notNull(),
});

export const entityImages = pgTable('entity_images', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  imageUrl: text('image_url').notNull(),
  imageType: imageTypeEnum('image_type').notNull(),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const entityFactions = pgTable('entity_factions', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  factionId: uuid('faction_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  role: varchar('role', { length: 255 }).default(''),
});

export const entityRelationships = pgTable('entity_relationships', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceEntityId: uuid('source_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  targetEntityId: uuid('target_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  relationshipType: varchar('relationship_type', { length: 255 }),
  weight: real('weight'),
});

export const points = pgTable('points', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  parentId: uuid('parent_id'),
  pointClass: pointClassEnum('point_class').notNull(),
  pointType: varchar('point_type', { length: 255 }),
  // coarseLevel: 3=CP3 (series/feature/book), 2=CP2 (season/act/chapter), 1=CP1 (episode/sequence/panel)
  coarseLevel: integer('coarse_level'),
  grainLevel: integer('grain_level'),
  title: varchar('title', { length: 512 }),
  summary: text('summary'),
  prose: text('prose'),
  ordinal: integer('ordinal'),
  breadcrumb: text('breadcrumb'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const pointCharacters = pgTable('point_characters', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  characterName: varchar('character_name', { length: 255 }),
  role: varchar('role', { length: 255 }),
});

export const pointGlyphs = pgTable('point_glyphs', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  glyphId: varchar('glyph_id', { length: 255 }),
  glyphDomain: varchar('glyph_domain', { length: 255 }),
  sourceField: varchar('source_field', { length: 255 }),
});

export const frameComponents = pgTable('frame_components', {
  id: uuid('id').primaryKey().defaultRandom(),
  framePointId: uuid('frame_point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  componentType: frameComponentTypeEnum('component_type').notNull(),
  content: text('content'),
  speaker: varchar('speaker', { length: 255 }),
  ordinal: integer('ordinal'),
});

export const narrativeThreads = pgTable('narrative_threads', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  description: text('description'),
  threadType: varchar('thread_type', { length: 255 }),
  color: varchar('color', { length: 32 }),
});

export const threadPoints = pgTable('thread_points', {
  id: uuid('id').primaryKey().defaultRandom(),
  threadId: uuid('thread_id')
    .notNull()
    .references(() => narrativeThreads.id, { onDelete: 'cascade' }),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  intensity: real('intensity'),
  position: real('position'),
});

export const jobs = pgTable('jobs', {
  id: uuid('id').primaryKey().defaultRandom(),
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  jobType: varchar('job_type', { length: 255 }).notNull(),
  status: jobStatusEnum('status').notNull().default('pending'),
  stage: varchar('stage', { length: 255 }),
  progress: integer('progress').default(0),
  result: jsonb('result'),
  error: text('error'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

// --- Relations ---

export const usersRelations = relations(users, ({ many }) => ({
  projects: many(projects),
}));

export const projectsRelations = relations(projects, ({ one, many }) => ({
  user: one(users, { fields: [projects.userId], references: [users.id] }),
  sources: many(sources),
  jobs: many(jobs),
}));

export const sourcesRelations = relations(sources, ({ one, many }) => ({
  project: one(projects, { fields: [sources.projectId], references: [projects.id] }),
  worldContext: many(worldContext),
  entities: many(entities),
  points: many(points),
  narrativeThreads: many(narrativeThreads),
  versions: many(sourceVersions),
}));

export const sourceVersionsRelations = relations(sourceVersions, ({ one }) => ({
  source: one(sources, { fields: [sourceVersions.sourceId], references: [sources.id] }),
}));

export const entitiesRelations = relations(entities, ({ one, many }) => ({
  source: one(sources, { fields: [entities.sourceId], references: [sources.id] }),
  fields: many(entityFields),
  evidence: many(entityEvidence),
  glyphs: many(entityGlyphs),
  aliases: many(entityAliases),
  images: many(entityImages),
  factions: many(entityFactions, { relationName: 'memberEntity' }),
  factionMembers: many(entityFactions, { relationName: 'factionEntity' }),
  outgoingRelationships: many(entityRelationships, { relationName: 'sourceEntity' }),
  incomingRelationships: many(entityRelationships, { relationName: 'targetEntity' }),
}));

export const entityFieldsRelations = relations(entityFields, ({ one }) => ({
  entity: one(entities, { fields: [entityFields.entityId], references: [entities.id] }),
}));

export const entityEvidenceRelations = relations(entityEvidence, ({ one }) => ({
  entity: one(entities, { fields: [entityEvidence.entityId], references: [entities.id] }),
}));

export const entityGlyphsRelations = relations(entityGlyphs, ({ one }) => ({
  entity: one(entities, { fields: [entityGlyphs.entityId], references: [entities.id] }),
}));

export const entityAliasesRelations = relations(entityAliases, ({ one }) => ({
  entity: one(entities, { fields: [entityAliases.entityId], references: [entities.id] }),
}));

export const entityImagesRelations = relations(entityImages, ({ one }) => ({
  entity: one(entities, { fields: [entityImages.entityId], references: [entities.id] }),
}));

export const entityFactionsRelations = relations(entityFactions, ({ one }) => ({
  entity: one(entities, {
    fields: [entityFactions.entityId],
    references: [entities.id],
    relationName: 'memberEntity',
  }),
  faction: one(entities, {
    fields: [entityFactions.factionId],
    references: [entities.id],
    relationName: 'factionEntity',
  }),
}));

export const entityRelationshipsRelations = relations(entityRelationships, ({ one }) => ({
  sourceEntity: one(entities, {
    fields: [entityRelationships.sourceEntityId],
    references: [entities.id],
    relationName: 'sourceEntity',
  }),
  targetEntity: one(entities, {
    fields: [entityRelationships.targetEntityId],
    references: [entities.id],
    relationName: 'targetEntity',
  }),
}));

export const pointsRelations = relations(points, ({ one, many }) => ({
  source: one(sources, { fields: [points.sourceId], references: [sources.id] }),
  parent: one(points, { fields: [points.parentId], references: [points.id], relationName: 'parentChild' }),
  children: many(points, { relationName: 'parentChild' }),
  characters: many(pointCharacters),
  glyphs: many(pointGlyphs),
  frameComponents: many(frameComponents),
  threadPoints: many(threadPoints),
}));

export const pointCharactersRelations = relations(pointCharacters, ({ one }) => ({
  point: one(points, { fields: [pointCharacters.pointId], references: [points.id] }),
  entity: one(entities, { fields: [pointCharacters.entityId], references: [entities.id] }),
}));

export const pointGlyphsRelations = relations(pointGlyphs, ({ one }) => ({
  point: one(points, { fields: [pointGlyphs.pointId], references: [points.id] }),
}));

export const frameComponentsRelations = relations(frameComponents, ({ one }) => ({
  framePoint: one(points, { fields: [frameComponents.framePointId], references: [points.id] }),
}));

export const narrativeThreadsRelations = relations(narrativeThreads, ({ one, many }) => ({
  source: one(sources, { fields: [narrativeThreads.sourceId], references: [sources.id] }),
  threadPoints: many(threadPoints),
}));

export const threadPointsRelations = relations(threadPoints, ({ one }) => ({
  thread: one(narrativeThreads, { fields: [threadPoints.threadId], references: [narrativeThreads.id] }),
  point: one(points, { fields: [threadPoints.pointId], references: [points.id] }),
}));

export const jobsRelations = relations(jobs, ({ one }) => ({
  project: one(projects, { fields: [jobs.projectId], references: [projects.id] }),
}));

// --- News / Notifications ---

export const newsPosts = pgTable('news_posts', {
  id: uuid('id').primaryKey().defaultRandom(),
  title: varchar('title', { length: 255 }).notNull(),
  version: varchar('version', { length: 20 }),
  category: varchar('category', { length: 50 }).notNull().default('update'), // 'update' | 'feature' | 'fix' | 'known_issue' | 'note'
  body: text('body').notNull(),
  tags: text('tags'), // comma-separated: 'pipeline,glyphs,frontend'
  pinned: boolean('pinned').notNull().default(false),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const newsReads = pgTable('news_reads', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  postId: uuid('post_id').notNull().references(() => newsPosts.id, { onDelete: 'cascade' }),
  readAt: timestamp('read_at', { withTimezone: true }).notNull().defaultNow(),
});

export const newsPostsRelations = relations(newsPosts, ({ many }) => ({
  reads: many(newsReads),
}));

export const newsReadsRelations = relations(newsReads, ({ one }) => ({
  user: one(users, { fields: [newsReads.userId], references: [users.id] }),
  post: one(newsPosts, { fields: [newsReads.postId], references: [newsPosts.id] }),
}));
