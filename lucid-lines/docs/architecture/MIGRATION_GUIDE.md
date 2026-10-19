# Lucid Lines AI — Migration Guide (Quick Start)

## Overview

This guide walks through migrating from the current architecture to Clean Architecture with siloed modules. We'll start with the **Project module** as the foundation, then migrate other modules incrementally.

---

## Phase 1: Foundation Setup (2 days)

### Step 1.1: Create Core Infrastructure

```bash
# Create new directory structure
mkdir -p src/core/{domain,ports,utils}
mkdir -p src/shared/{persistence,ai,queue,web}
mkdir -p src/composition
```

### Step 1.2: Install Additional Dependencies

```bash
npm install reflect-metadata inversify  # For DI
npm install --save-dev @testcontainers/postgresql  # For integration tests
```

### Step 1.3: Implement Core Types

**File:** `src/core/utils/result.ts`

```typescript
export type Result<T, E = Error> = 
  | { ok: true; value: T }
  | { ok: false; error: E };

export const Result = {
  ok: <T>(value: T): Result<T, never> => ({ ok: true, value }),
  err: <E>(error: E): Result<never, E> => ({ ok: false, error }),
  
  map: <T, U, E>(
    result: Result<T, E>,
    fn: (value: T) => U
  ): Result<U, E> => {
    if (result.ok) return Result.ok(fn(result.value));
    return result;
  },
  
  flatMap: <T, U, E>(
    result: Result<T, E>,
    fn: (value: T) => Result<U, E>
  ): Result<U, E> => {
    if (result.ok) return fn(result.value);
    return result;
  }
};
```

### Step 1.4: Define Ports (Interfaces)

**File:** `src/core/ports/logger.port.ts`

```typescript
export interface LoggerPort {
  info(message: string, meta?: Record<string, unknown>): void;
  warn(message: string, meta?: Record<string, unknown>): void;
  error(message: string, error: Error, meta?: Record<string, unknown>): void;
  debug(message: string, meta?: Record<string, unknown>): void;
}
```

**File:** `src/core/ports/id-provider.port.ts`

```typescript
export interface IdProviderPort {
  generate(): string;
}
```

---

## Phase 2: Create First Module — Project (3 days)

### Step 2.1: Define Value Objects

**File:** `src/modules/project/domain/value-objects/project-id.ts`

```typescript
import { Result } from '../../../../core/utils/result.js';

export class ProjectId {
  private constructor(public readonly value: string) {}

  static create(value: string): Result<ProjectId, ValidationError> {
    if (!value || value.length !== 36) {
      return Result.err(new ValidationError('Invalid UUID format'));
    }
    return Result.ok(new ProjectId(value));
  }

  static generate(provider: IdProviderPort): ProjectId {
    return new ProjectId(provider.generate());
  }

  equals(other: ProjectId): boolean {
    return this.value === other.value;
  }
}

export class ValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ValidationError';
  }
}
```

**File:** `src/modules/project/domain/value-objects/project-name.ts`

```typescript
export class ProjectName {
  private constructor(public readonly value: string) {}

  static create(value: string): Result<ProjectName, ValidationError> {
    const trimmed = value?.trim();
    if (!trimmed || trimmed.length < 1) {
      return Result.err(new ValidationError('Project name is required'));
    }
    if (trimmed.length > 255) {
      return Result.err(new ValidationError('Project name too long (max 255 chars)'));
    }
    return Result.ok(new ProjectName(trimmed));
  }
}
```

### Step 2.2: Define Domain Entity

**File:** `src/modules/project/domain/project.entity.ts`

```typescript
import { Result } from '../../../core/utils/result.js';
import { ProjectId } from './value-objects/project-id.js';
import { ProjectName } from './value-objects/project-name.js';
import { UserId } from '../../user/domain/value-objects/user-id.js';

export type ProjectType = 'series' | 'feature' | 'short_film' | 'comic_book' | 'novel';
export type ProjectStatus = 'bootstrap' | 'active' | 'archived';

export interface CreateProjectProps {
  id: ProjectId;
  userId: UserId;
  name: ProjectName;
  description?: string;
  type: ProjectType;
}

export class Project {
  private constructor(
    public readonly id: ProjectId,
    public readonly userId: UserId,
    private name: ProjectName,
    private description: string,
    private type: ProjectType,
    private status: ProjectStatus,
    private mediaStyle: string | null,
    public readonly createdAt: Date,
    private updatedAt: Date
  ) {}

  // Factory method with validation
  static create(props: CreateProjectProps): Result<Project, ValidationError> {
    return Result.ok(new Project(
      props.id,
      props.userId,
      props.name,
      props.description ?? '',
      props.type,
      'bootstrap',
      null,
      new Date(),
      new Date()
    ));
  }

  // Reconstitute from persistence (no validation needed)
  static reconstitute(props: {
    id: ProjectId;
    userId: UserId;
    name: ProjectName;
    description: string;
    type: ProjectType;
    status: ProjectStatus;
    mediaStyle: string | null;
    createdAt: Date;
    updatedAt: Date;
  }): Project {
    return new Project(
      props.id,
      props.userId,
      props.name,
      props.description,
      props.type,
      props.status,
      props.mediaStyle,
      props.createdAt,
      props.updatedAt
    );
  }

  // Domain methods (business logic)
  updateName(name: ProjectName): void {
    this.name = name;
    this.updatedAt = new Date();
  }

  updateMediaStyle(style: string): void {
    this.mediaStyle = style;
    this.updatedAt = new Date();
  }

  activate(): void {
    this.status = 'active';
    this.updatedAt = new Date();
  }

  archive(): void {
    this.status = 'archived';
    this.updatedAt = new Date();
  }

  isActive(): boolean {
    return this.status === 'active';
  }

  isArchived(): boolean {
    return this.status === 'archived';
  }

  // Getters for private fields
  getName(): ProjectName {
    return this.name;
  }

  getDescription(): string {
    return this.description;
  }

  getType(): ProjectType {
    return this.type;
  }

  getStatus(): ProjectStatus {
    return this.status;
  }

  getMediaStyle(): string | null {
    return this.mediaStyle;
  }

  getUpdatedAt(): Date {
    return this.updatedAt;
  }
}
```

### Step 2.3: Define Repository Port

**File:** `src/modules/project/domain/project.repository.port.ts`

```typescript
import { Result } from '../../../core/utils/result.js';
import { Project, ProjectId } from './project.entity.js';
import { UserId } from '../../user/domain/value-objects/user-id.js';

export interface ProjectRepositoryPort {
  findById(id: ProjectId): Promise<Result<Project, ProjectNotFoundError>>;
  findByUserId(userId: UserId): Promise<Project[]>;
  findByNameAndUser(name: string, userId: UserId): Promise<Project | null>;
  exists(name: string, userId: UserId): Promise<boolean>;
  save(project: Project): Promise<Result<void, PersistenceError>>;
  delete(id: ProjectId): Promise<Result<void, PersistenceError>>;
}

export class ProjectNotFoundError extends Error {
  constructor(id: ProjectId) {
    super(`Project not found: ${id.value}`);
    this.name = 'ProjectNotFoundError';
  }
}

export class PersistenceError extends Error {
  constructor(message: string) {
    super(`Persistence error: ${message}`);
    this.name = 'PersistenceError';
  }
}
```

### Step 2.4: Create Application Commands

**File:** `src/modules/project/application/commands/create-project.command.ts`

```typescript
import { Result } from '../../../../core/utils/result.js';
import { LoggerPort } from '../../../../core/ports/logger.port.js';
import { IdProviderPort } from '../../../../core/ports/id-provider.port.js';
import { Project, ProjectType } from '../../domain/project.entity.js';
import { ProjectId } from '../../domain/value-objects/project-id.js';
import { ProjectName } from '../../domain/value-objects/project-name.js';
import { ProjectRepositoryPort } from '../../domain/project.repository.port.js';
import { UserId } from '../../../user/domain/value-objects/user-id.js';

export interface CreateProjectCommand {
  userId: string;
  name: string;
  description?: string;
  type: ProjectType;
}

export class CreateProjectHandler {
  constructor(
    private readonly projectRepo: ProjectRepositoryPort,
    private readonly logger: LoggerPort,
    private readonly idProvider: IdProviderPort
  ) {}

  async execute(command: CreateProjectCommand): Promise<Result<Project, DomainError>> {
    this.logger.info('Creating project', { name: command.name, userId: command.userId });

    // 1. Validate and create value objects
    const userId = UserId.create(command.userId);
    if (!userId.ok) return userId;

    const name = ProjectName.create(command.name);
    if (!name.ok) return name;

    const id = ProjectId.generate(this.idProvider);

    // 2. Check for duplicates
    const exists = await this.projectRepo.exists(name.value.value, userId.value);
    if (exists) {
      return Result.err(new DuplicateProjectError(command.name));
    }

    // 3. Create domain entity
    const project = Project.create({
      id,
      userId: userId.value,
      name: name.value,
      description: command.description,
      type: command.type
    });

    if (!project.ok) return project;

    // 4. Persist
    const saved = await this.projectRepo.save(project.value);
    if (!saved.ok) return saved;

    this.logger.info('Project created', { projectId: id.value });
    return Result.ok(project.value);
  }
}

export class DomainError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DomainError';
  }
}

export class DuplicateProjectError extends DomainError {
  constructor(name: string) {
    super(`Project with name "${name}" already exists`);
    this.name = 'DuplicateProjectError';
  }
}
```

### Step 2.5: Create Infrastructure Adapter

**File:** `src/modules/project/infrastructure/project.repository.ts`

```typescript
import { eq, and } from 'drizzle-orm';
import { Result } from '../../../core/utils/result.js';
import type { DrizzleDatabase } from '../../../shared/persistence/drizzle/types.js';
import { projects } from '../../../db/schema.js';
import { Project } from '../domain/project.entity.js';
import { ProjectId } from '../domain/value-objects/project-id.js';
import { ProjectName } from '../domain/value-objects/project-name.js';
import { UserId } from '../../user/domain/value-objects/user-id.js';
import { 
  ProjectRepositoryPort, 
  ProjectNotFoundError, 
  PersistenceError 
} from '../domain/project.repository.port.js';

export class ProjectRepository implements ProjectRepositoryPort {
  constructor(private readonly db: DrizzleDatabase) {}

  async findById(id: ProjectId): Promise<Result<Project, ProjectNotFoundError>> {
    const [row] = await this.db
      .select()
      .from(projects)
      .where(eq(projects.id, id.value))
      .limit(1);

    if (!row) {
      return Result.err(new ProjectNotFoundError(id));
    }

    return Result.ok(this.toDomain(row));
  }

  async findByUserId(userId: UserId): Promise<Project[]> {
    const rows = await this.db
      .select()
      .from(projects)
      .where(eq(projects.userId, userId.value));

    return rows.map(row => this.toDomain(row));
  }

  async findByNameAndUser(name: string, userId: UserId): Promise<Project | null> {
    const [row] = await this.db
      .select()
      .from(projects)
      .where(and(
        eq(projects.name, name),
        eq(projects.userId, userId.value)
      ))
      .limit(1);

    return row ? this.toDomain(row) : null;
  }

  async exists(name: string, userId: UserId): Promise<boolean> {
    const project = await this.findByNameAndUser(name, userId);
    return project !== null;
  }

  async save(project: Project): Promise<Result<void, PersistenceError>> {
    try {
      const data = this.toPersistence(project);
      
      await this.db
        .insert(projects)
        .values(data)
        .onConflictDoUpdate({
          target: projects.id,
          set: {
            name: data.name,
            description: data.description,
            status: data.status,
            mediaStyle: data.mediaStyle,
            updatedAt: data.updatedAt
          }
        });

      return Result.ok(undefined);
    } catch (error) {
      return Result.err(new PersistenceError(String(error)));
    }
  }

  async delete(id: ProjectId): Promise<Result<void, PersistenceError>> {
    try {
      await this.db
        .delete(projects)
        .where(eq(projects.id, id.value));

      return Result.ok(undefined);
    } catch (error) {
      return Result.err(new PersistenceError(String(error)));
    }
  }

  private toDomain(row: typeof projects.$inferSelect): Project {
    return Project.reconstitute({
      id: ProjectId.create(row.id).value!,
      userId: UserId.create(row.userId).value!,
      name: ProjectName.create(row.name).value!,
      description: row.description ?? '',
      type: row.projectType as ProjectType,
      status: row.status as ProjectStatus,
      mediaStyle: row.mediaStyle ?? null,
      createdAt: row.createdAt,
      updatedAt: row.updatedAt
    });
  }

  private toPersistence(project: Project): typeof projects.$inferInsert {
    return {
      id: project.id.value,
      userId: project.userId.value,
      name: project.getName().value,
      description: project.getDescription(),
      projectType: project.getType(),
      status: project.getStatus(),
      mediaStyle: project.getMediaStyle(),
      createdAt: project.createdAt,
      updatedAt: project.getUpdatedAt()
    };
  }
}
```

### Step 2.6: Create Presentation Controller

**File:** `src/modules/project/presentation/project.controller.ts`

```typescript
import type { FastifyInstance } from 'fastify';
import { z } from 'zod';
import { CreateProjectHandler } from '../application/commands/create-project.command.js';
import { CreateProjectDto, ProjectDto } from './project.dtos.js';

const createProjectSchema = z.object({
  name: z.string().min(1).max(255),
  description: z.string().optional(),
  type: z.enum(['series', 'feature', 'short_film', 'comic_book', 'novel'])
});

export class ProjectController {
  constructor(
    private readonly createProjectHandler: CreateProjectHandler
    // Add other handlers...
  ) {}

  async registerRoutes(app: FastifyInstance): Promise<void> {
    // POST /projects
    app.post('/projects', { preHandler: [authenticate] }, async (request, reply) => {
      const parsed = createProjectSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: parsed.error.issues.map(i => i.message).join(', ')
        });
      }

      const result = await this.createProjectHandler.execute({
        userId: request.jwtUser.id,
        ...parsed.data
      });

      if (!result.ok) {
        const status = result.error.name === 'DuplicateProjectError' ? 409 : 400;
        return reply.status(status).send({
          success: false,
          error: result.error.message
        });
      }

      return reply.status(201).send({
        success: true,
        data: ProjectDto.fromDomain(result.value)
      });
    });

    // Add other routes...
  }
}
```

**File:** `src/modules/project/presentation/project.dtos.ts`

```typescript
import { Project } from '../domain/project.entity.js';

export class ProjectDto {
  constructor(
    public readonly id: string,
    public readonly name: string,
    public readonly description: string,
    public readonly type: string,
    public readonly status: string,
    public readonly mediaStyle: string | null,
    public readonly createdAt: string
  ) {}

  static fromDomain(project: Project): ProjectDto {
    return new ProjectDto(
      project.id.value,
      project.getName().value,
      project.getDescription(),
      project.getType(),
      project.getStatus(),
      project.getMediaStyle(),
      project.createdAt.toISOString()
    );
  }
}

export interface CreateProjectDto {
  name: string;
  description?: string;
  type: 'series' | 'feature' | 'short_film' | 'comic_book' | 'novel';
}
```

---

## Phase 3: Dependency Injection Setup (1 day)

### Step 3.1: Create Container

**File:** `src/composition/container.ts`

```typescript
import 'reflect-metadata';
import { Container as InversifyContainer } from 'inversify';

export const TYPES = {
  // Core
  Logger: Symbol.for('Logger'),
  IdProvider: Symbol.for('IdProvider'),
  DateProvider: Symbol.for('DateProvider'),
  
  // Infrastructure
  Database: Symbol.for('Database'),
  JobQueue: Symbol.for('JobQueue'),
  LlmClient: Symbol.for('LlmClient'),
  ImageGenClient: Symbol.for('ImageGenClient'),
  
  // Repositories
  ProjectRepository: Symbol.for('ProjectRepository'),
  EntityRepository: Symbol.for('EntityRepository'),
  // ...
  
  // Handlers
  CreateProjectHandler: Symbol.for('CreateProjectHandler'),
  // ...
  
  // Controllers
  ProjectController: Symbol.for('ProjectController'),
  // ...
};

export const container = new InversifyContainer();
```

### Step 3.2: Register Dependencies

**File:** `src/composition/modules.ts`

```typescript
import { container, TYPES } from './container.js';
import { db } from '../db/index.js';
import { PinoLogger } from '../shared/logging/pino.logger.js';
import { UuidProvider } from '../shared/id/uuid.provider.js';
import { ProjectRepository } from '../modules/project/infrastructure/project.repository.js';
import { CreateProjectHandler } from '../modules/project/application/commands/create-project.command.js';
import { ProjectController } from '../modules/project/presentation/project.controller.js';

export function registerDependencies(): void {
  // Core
  container.bind(TYPES.Logger).toConstantValue(new PinoLogger());
  container.bind(TYPES.IdProvider).to(UuidProvider).inSingletonScope();
  container.bind(TYPES.Database).toConstantValue(db);
  
  // Repositories
  container.bind(TYPES.ProjectRepository)
    .toDynamicValue(ctx => new ProjectRepository(ctx.container.get(TYPES.Database)))
    .inSingletonScope();
  
  // Handlers
  container.bind(TYPES.CreateProjectHandler)
    .toDynamicValue(ctx => new CreateProjectHandler(
      ctx.container.get(TYPES.ProjectRepository),
      ctx.container.get(TYPES.Logger),
      ctx.container.get(TYPES.IdProvider)
    ));
  
  // Controllers
  container.bind(TYPES.ProjectController)
    .toDynamicValue(ctx => new ProjectController(
      ctx.container.get(TYPES.CreateProjectHandler)
    ));
}
```

### Step 3.3: Update App Entry Point

**File:** `src/app.ts`

```typescript
import Fastify from 'fastify';
import { registerDependencies, container, TYPES } from './composition/modules.js';
import type { ProjectController } from './modules/project/presentation/project.controller.js';

export async function createApp(): Promise<FastifyInstance> {
  // Register all dependencies
  registerDependencies();
  
  const app = Fastify({
    logger: { level: process.env.LOG_LEVEL || 'info' }
  });
  
  // Register plugins
  await app.register(cors, { origin: true, credentials: true });
  await app.register(jwt, { secret: process.env.JWT_SECRET! });
  
  // Register routes from controllers
  const projectController = container.get<ProjectController>(TYPES.ProjectController);
  await projectController.registerRoutes(app);
  
  // Register other controllers...
  
  return app;
}

// Entry point
async function main() {
  const app = await createApp();
  await app.listen({ port: 3000 });
}

main();
```

---

## Phase 4: Testing (Parallel with migration)

### Step 4.1: Unit Test Example

**File:** `src/modules/project/domain/project.entity.test.ts`

```typescript
import { describe, it, expect } from 'vitest';
import { Project } from './project.entity.js';
import { ProjectId } from './value-objects/project-id.js';
import { ProjectName } from './value-objects/project-name.js';
import { UserId } from '../../user/domain/value-objects/user-id.js';

describe('Project', () => {
  const validProps = {
    id: ProjectId.create('550e8400-e29b-41d4-a716-446655440000').value!,
    userId: UserId.create('550e8400-e29b-41d4-a716-446655440001').value!,
    name: ProjectName.create('Test Project').value!,
    type: 'series' as const
  };

  it('should create a valid project', () => {
    const result = Project.create(validProps);
    
    expect(result.ok).toBe(true);
    expect(result.value!.getName().value).toBe('Test Project');
    expect(result.value!.getStatus()).toBe('bootstrap');
  });

  it('should update name and track updatedAt', () => {
    const project = Project.create(validProps).value!;
    const originalUpdatedAt = project.getUpdatedAt();
    
    // Wait a tick
    await new Promise(r => setTimeout(r, 10));
    
    project.updateName(ProjectName.create('New Name').value!);
    
    expect(project.getName().value).toBe('New Name');
    expect(project.getUpdatedAt().getTime()).toBeGreaterThan(originalUpdatedAt.getTime());
  });

  it('should archive and prevent modifications', () => {
    const project = Project.create(validProps).value!;
    project.archive();
    
    expect(project.isArchived()).toBe(true);
    expect(project.isActive()).toBe(false);
  });
});
```

### Step 4.2: Integration Test Example

**File:** `src/modules/project/infrastructure/project.repository.test.ts`

```typescript
import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { PostgreSqlContainer } from '@testcontainers/postgresql';
import { drizzle } from 'drizzle-orm/postgres-js';
import postgres from 'postgres';
import { ProjectRepository } from './project.repository.js';
import { Project } from '../domain/project.entity.js';
import { ProjectId } from '../domain/value-objects/project-id.js';
import { ProjectName } from '../domain/value-objects/project-name.js';
import { UserId } from '../../user/domain/value-objects/user-id.js';

describe('ProjectRepository Integration', () => {
  let container: PostgreSqlContainer;
  let repository: ProjectRepository;
  
  beforeAll(async () => {
    container = await new PostgreSqlContainer().start();
    const client = postgres(container.getConnectionUri());
    const db = drizzle(client);
    
    // Run migrations
    await runMigrations(db);
    
    repository = new ProjectRepository(db);
  });
  
  afterAll(async () => {
    await container.stop();
  });

  it('should save and retrieve a project', async () => {
    const project = Project.create({
      id: ProjectId.create('550e8400-e29b-41d4-a716-446655440000').value!,
      userId: UserId.create('550e8400-e29b-41d4-a716-446655440001').value!,
      name: ProjectName.create('Integration Test').value!,
      type: 'series'
    }).value!;
    
    // Save
    const saved = await repository.save(project);
    expect(saved.ok).toBe(true);
    
    // Retrieve
    const found = await repository.findById(project.id);
    expect(found.ok).toBe(true);
    expect(found.value!.getName().value).toBe('Integration Test');
  });
});
```

---

## Phase 5: Migrate Other Modules (Ongoing)

After Project module is complete, follow the same pattern:

1. **Source Module** (3 days) — Document/script management
2. **Entity Module** (4 days) — Character/location entities + enrichment
3. **Pipeline Module** (4 days) — Job orchestration + stages
4. **Image Generation Module** (3 days) — Prompt building + generation
5. **Narrative Module** (3 days) — Points + threads

### Migration Order

```
Week 1: Foundation + Project Module
├── Day 1-2: Core infrastructure, Result type, ports
├── Day 3-4: Project domain + application
└── Day 5: Project infrastructure + controller

Week 2: Source + Entity Modules
├── Day 1-2: Source module (document management)
└── Day 3-5: Entity module (characters, enrichment)

Week 3: Pipeline + Image Generation
├── Day 1-2: Pipeline module (job orchestration)
└── Day 3-5: Image generation module

Week 4: Narrative + Cleanup
├── Day 1-2: Narrative module (points, threads)
└── Day 3-5: Remove legacy code, integration testing
```

---

## Common Patterns

### Pattern 1: Handling Results

```typescript
// ❌ Old way
try {
  const project = await db.select().from(projects).where(...);
  if (!project) throw new Error('Not found');
  // ...
} catch (error) {
  return reply.status(500).send({ error: error.message });
}

// ✅ New way
const result = await repository.findById(id);
if (!result.ok) {
  const status = result.error instanceof ProjectNotFoundError ? 404 : 500;
  return reply.status(status).send({ error: result.error.message });
}
const project = result.value;
```

### Pattern 2: Dependency Injection

```typescript
// ❌ Old way — hardcoded dependencies
import { db } from '../db/index.js';
export async function createProject(data) {
  return await db.insert(projects).values(data);
}

// ✅ New way — injected dependencies
export class CreateProjectHandler {
  constructor(private readonly projectRepo: ProjectRepositoryPort) {}
  
  async execute(command: CreateProjectCommand) {
    return await this.projectRepo.save(project);
  }
}
```

### Pattern 3: Validation

```typescript
// ❌ Old way — validation in route
app.post('/projects', async (req, res) => {
  if (!req.body.name || req.body.name.length > 255) {
    return res.status(400).send({ error: 'Invalid name' });
  }
  // ...
});

// ✅ New way — validation in value object
const name = ProjectName.create(input.name);
if (!name.ok) {
  return Result.err(name.error);
}
```

---

## Troubleshooting

### Issue: Circular Dependencies

**Solution:** Use interfaces (ports) and dependency injection. Never import concrete implementations.

```typescript
// ❌ Bad — imports concrete implementation
import { ProjectRepository } from '../infrastructure/project.repository.js';

// ✅ Good — depends on interface only
import type { ProjectRepositoryPort } from '../domain/project.repository.port.js';
```

### Issue: Too Many Files

**Concern:** This creates a lot of files!

**Response:** Yes, and that's good:
- Each file has a single responsibility
- Easy to find where things are
- Easy to test in isolation
- Easy to delete when no longer needed

Use barrel exports to simplify imports:

```typescript
// src/modules/project/index.ts
export * from './domain/project.entity.js';
export * from './domain/project.repository.port.js';
export * from './application/commands/create-project.command.js';
// ...
```

### Issue: Boilerplate Code

**Concern:** Value objects feel like boilerplate.

**Response:** Create a code generator or snippets:

```bash
# Example CLI tool
npm run generate:value-object ProjectDescription --module=project
```

---

## Summary

| Aspect | Before | After |
|--------|--------|-------|
| **Coupling** | Tight — everything connected | Loose — modules independent |
| **Testability** | Hard — needs DB + HTTP | Easy — pure domain logic |
| **Scalability** | Monolith only | Microservices-ready |
| **Onboarding** | Hard to understand | Clear module boundaries |
| **Bugs** | Hard to trace | Isolated by layer |
| **Deployment** | All-or-nothing | Module-by-module |

---

**Questions?** Refer to:
- `ARCHITECTURE_AUDIT.md` — Full audit and reasoning
- `ARCHITECTURE_DIAGRAM.md` — Visual diagrams
- This guide — Step-by-step migration
