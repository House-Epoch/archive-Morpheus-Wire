# Lucid Lines AI — Architecture Audit Report
**Date:** 2026-03-17  
**Scope:** Full-stack architecture review for clean, scalable, siloed operations  
**Auditor:** Kimi Code CLI  

---

## Executive Summary

**Current State Grade: C+** — Functional but tightly coupled

The Lucid Lines AI codebase demonstrates solid engineering practices with TypeScript, Drizzle ORM, BullMQ, and modular directory organization. However, it lacks **clean architecture boundaries**, resulting in:

- Business logic leaking into HTTP routes
- Database dependencies permeating all layers  
- Tight coupling to external services (Grok, Replicate, Supabase)
- No dependency injection — difficult to test in isolation
- Cross-cutting concerns duplicated across modules

**Recommendation:** Implement a **Layered Hexagonal Architecture** with clear domain boundaries, dependency inversion, and siloed microservices-ready modules.

---

## Part 1: Current Architecture Analysis

### 1.1 Directory Structure

```
src/
├── api/              # External API clients (Grok)
├── context_engine/   # NLP/AI domain logic
│   ├── extraction/   # Script parsing, entity extraction
│   ├── enrichment/   # Entity enrichment, graph building
│   ├── glyphs/       # Glyph system for image prompting
│   ├── ingestion/    # Image analysis
│   └── structure/    # Point hierarchy, composition
├── db/               # Database schema & connection
├── jobs/             # BullMQ job processors
├── lib/              # Utilities (pipeline logger)
├── middleware/       # Fastify middleware (auth)
├── routes/           # Fastify route handlers (18 files)
├── services/         # External service integrations
└── types/            # Shared TypeScript types
```

**Verdict:** Good organization by *function* but lacks *layer* separation.

### 1.2 Coupling Analysis

| Layer | Current Dependencies | Issue Severity |
|-------|---------------------|----------------|
| **Routes** | Direct DB access, schema imports, service calls, context_engine | 🔴 Critical |
| **Services** | DB, external APIs, context_engine | 🟡 High |
| **Context Engine** | DB (indirect via services), external APIs | 🟡 High |
| **Jobs** | DB, services, context_engine | 🟡 High |
| **DB** | None (good) | 🟢 Low |

### 1.3 Critical Issues Identified

#### 🔴 Issue 1: Routes as Business Logic Containers

**Example:** `src/routes/entities.ts` (559 lines)

```typescript
// Route handler contains 200+ lines of enrichment logic
app.post('/entities/:id/enrich', async (request, reply) => {
  // 1. DB queries
  // 2. Grok API calls  
  // 3. Prompt construction
  // 4. JSON parsing
  // 5. DB writes
  // 6. Error handling
});
```

**Problems:**
- Cannot unit test enrichment logic without HTTP server
- Cannot reuse enrichment logic elsewhere
- Route is bound to specific DB schema
- Error handling mixed with business logic

#### 🔴 Issue 2: Direct Database Access Everywhere

**Pattern Found:** 35 files import `db` from `../db/index.js`

```typescript
// In routes, services, jobs, context_engine
import { db } from '../db/index.js';
import { entities, entityFields } from '../db/schema.js';

// Direct queries scattered throughout
await db.select().from(entities).where(eq(entities.id, id));
```

**Problems:**
- Schema changes break multiple layers
- No abstraction for data access patterns
- Cannot swap database implementation
- Queries duplicated across routes

#### 🔴 Issue 3: External Service Coupling

**Pattern:** Services instantiated as module-level singletons

```typescript
// src/api/grok.ts — API client with hardcoded config
const MODEL = 'grok-4-1-fast';
const XAI_BASE_URL = 'https://api.x.ai/v1';

function getClient(): OpenAI {
  const apiKey = process.env.XAI_API_KEY; // Direct env access
  return new OpenAI({ apiKey, baseURL: XAI_BASE_URL });
}
```

**Problems:**
- Cannot mock for testing
- Cannot swap LLM provider (Anthropic, OpenAI, local)
- Rate limiting logic embedded in client
- No circuit breaker or retry strategy

#### 🟡 Issue 4: Context Engine Monolith

`src/context_engine/` is a **monolith within a monolith**:

```
context_engine/
├── extraction/     # 12 files — script parsing
├── enrichment/     # 4 files — entity enrichment
├── glyphs/         # 4 files — prompt engineering
├── structure/      # 4 files — point hierarchy
├── ingestion/      # 2 files — image analysis
├── engine.ts       # Orchestrator
└── types.ts        # Shared types
```

**Problems:**
- No clear public API boundary
- Internal modules import each other chaotically
- Cannot deploy extraction separately from enrichment
- Testing requires loading entire context_engine

#### 🟡 Issue 5: Job Queue Coupling

```typescript
// src/jobs/queue.ts — Queue is global singleton
let bootstrapQueue: Queue | null = null;

export function getBootstrapQueue(): Queue {
  if (!bootstrapQueue) {
    bootstrapQueue = new Queue(BOOTSTRAP_QUEUE, { connection: getRedisOpts() });
  }
  return bootstrapQueue;
}
```

**Problems:**
- Cannot have multiple queue instances
- Redis connection not injectable
- Job processors tightly coupled to handlers

### 1.4 Dependency Graph Visualization

```
┌─────────────────────────────────────────────────────────────────┐
│                         PRESENTATION                             │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │  Routes  │  │  Routes  │  │  Routes  │  │   Jobs   │        │
│  │  Auth    │  │ Entities │  │ Pipeline │  │Bootstrap │        │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘        │
└───────┼─────────────┼─────────────┼─────────────┼──────────────┘
        │             │             │             │
        ▼             ▼             ▼             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      BUSINESS LOGIC                              │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │              Context Engine (Monolith)                   │    │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐   │    │
│  │  │Extraction│ │Enrichment│ │  Glyphs  │ │ Structure│   │    │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘   │    │
│  └─────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
        │             │             │             │
        ▼             ▼             ▼             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      DATA ACCESS                                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │   DB     │  │   DB     │  │   DB     │  │   DB     │        │
│  │ entities │  │  points  │  │  sources │  │   jobs   │        │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │
└─────────────────────────────────────────────────────────────────┘
        │             │             │             │
        ▼             ▼             ▼             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    EXTERNAL SERVICES                             │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │   Grok   │  │ Replicate│  │Supabase  │  │  Redis   │        │
│  │   (xAI)  │  │   (AI)   │  │(Storage) │  │ (Queue)  │        │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │
└─────────────────────────────────────────────────────────────────┘

❌ Problems:
1. Routes directly access DB (skip business logic layer)
2. Context Engine modules call each other directly
3. No ports/adapters — concrete implementations everywhere
4. External services instantiated globally
```

---

## Part 2: Target Architecture — Clean Siloed Design

### 2.1 Architectural Style: Hexagonal (Ports & Adapters) + Vertical Slicing

**Principles:**
1. **Dependency Inversion:** Dependencies point inward toward domain
2. **Vertical Slicing:** Features are siloed (project, entity, pipeline, image-gen)
3. **Ports & Adapters:** External concerns are pluggable
4. **CQRS for Reads:** Separate read models from write models

### 2.2 Target Directory Structure

```
src/
├── core/                          # Shared kernel (minimal)
│   ├── domain/
│   │   ├── base/                  # Entity base classes, value objects
│   │   ├── events/                # Domain events
│   │   └── errors/                # Domain errors
│   ├── ports/
│   │   ├── logger.port.ts         # Logger interface
│   │   ├── id-provider.port.ts    # UUID generator interface
│   │   └── date-provider.port.ts  # Time interface
│   └── utils/
│       └── result.ts              # Either/Result type
│
├── shared/                        # Infrastructure (adapters for core ports)
│   ├── persistence/
│   │   ├── drizzle/               # Drizzle ORM adapter
│   │   ├── supabase/              # Supabase storage adapter
│   │   └── redis/                 # Redis adapter
│   ├── ai/
│   │   ├── grok.adapter.ts        # Grok LLM adapter
│   │   ├── anthropic.adapter.ts   # Claude adapter
│   │   └── llm.port.ts            # LLM interface
│   ├── image/
│   │   ├── replicate.adapter.ts   # Replicate adapter
│   │   └── image-gen.port.ts      # Image generation interface
│   ├── queue/
│   │   ├── bullmq.adapter.ts      # BullMQ adapter
│   │   └── job-queue.port.ts      # Queue interface
│   └── web/
│       ├── fastify/               # Fastify adapter
│       └── middleware/
│
├── modules/                       # Vertical slices (siloed domains)
│   ├── project/                   # ◈ Project Management
│   │   ├── domain/
│   │   │   ├── project.entity.ts
│   │   │   ├── project.repository.port.ts
│   │   │   └── project-created.event.ts
│   │   ├── application/
│   │   │   ├── commands/
│   │   │   │   ├── create-project.command.ts
│   │   │   │   └── update-project.command.ts
│   │   │   ├── queries/
│   │   │   │   ├── get-project.query.ts
│   │   │   │   └── list-projects.query.ts
│   │   │   └── services/
│   │   │       └── project-service.ts
│   │   ├── infrastructure/
│   │   │   ├── project.repository.ts    # Implements repository.port.ts
│   │   │   └── project.mapper.ts
│   │   └── presentation/
│   │       ├── project.controller.ts    # Fastify route handler
│   │       └── project.dtos.ts          # Request/response DTOs
│   │
│   ├── source/                    # ◈ Document/Script Management
│   │   ├── domain/
│   │   ├── application/
│   │   ├── infrastructure/
│   │   └── presentation/
│   │
│   ├── entity/                    # ◈ Character/Entity Management
│   │   ├── domain/
│   │   │   ├── entity.entity.ts
│   │   │   ├── entity-fields.vo.ts
│   │   │   ├── entity.repository.port.ts
│   │   │   └── enrichment.service.ts    # Domain service
│   │   ├── application/
│   │   │   ├── commands/
│   │   │   ├── queries/
│   │   │   └── events/
│   │   ├── infrastructure/
│   │   │   ├── entity.repository.ts
│   │   │   └── enrichment.adapter.ts    # Calls LLM port
│   │   └── presentation/
│   │       └── entity.controller.ts
│   │
│   ├── narrative/                 # ◈ Points, Threads, Structure
│   │   ├── domain/
│   │   │   ├── point.entity.ts
│   │   │   ├── thread.entity.ts
│   │   │   └── hierarchy.service.ts
│   │   ├── application/
│   │   └── infrastructure/
│   │
│   ├── pipeline/                  # ◈ Bootstrap Pipeline (orchestrator)
│   │   ├── domain/
│   │   │   ├── pipeline.entity.ts
│   │   │   ├── job.entity.ts
│   │   │   ├── stage.enum.ts
│   │   │   └── pipeline.orchestrator.ts
│   │   ├── application/
│   │   │   ├── commands/
│   │   │   │   ├── start-bootstrap.command.ts
│   │   │   │   ├── confirm-entities.command.ts
│   │   │   │   └── rerun-stages.command.ts
│   │   │   ├── queries/
│   │   │   │   └── get-job-status.query.ts
│   │   │   └── stages/              # Stage implementations
│   │   │       ├── ingest.stage.ts
│   │   │       ├── extract-entities.stage.ts
│   │   │       ├── extract-points.stage.ts
│   │   │       ├── enrich.stage.ts
│   │   │       └── glyph.stage.ts
│   │   ├── infrastructure/
│   │   │   ├── job.repository.ts
│   │   │   └── pipeline.queue.ts
│   │   └── presentation/
│   │       └── pipeline.controller.ts
│   │
│   ├── image-generation/          # ◈ Reference Images, Covers
│   │   ├── domain/
│   │   │   ├── image-request.entity.ts
│   │   │   ├── prompt-builder.service.ts
│   │   │   └── image.repository.port.ts
│   │   ├── application/
│   │   │   ├── commands/
│   │   │   │   ├── generate-portrait.command.ts
│   │   │   │   ├── generate-scene.command.ts
│   │   │   │   └── generate-cover.command.ts
│   │   │   └── queries/
│   │   └── infrastructure/
│   │       ├── image.repository.ts
│   │       └── prompt-builder.adapter.ts
│   │
│   └── glyph-system/              # ◈ Glyph DSL (separate module)
│       ├── domain/
│       │   ├── glyph.grammar.ts
│       │   ├── glyph-compiler.service.ts
│       │   └── glyph-library.ts
│       └── application/
│
├── composition/                   # Root composition (DI container)
│   ├── container.ts               # Dependency injection setup
│   ├── modules.ts                 # Module registration
│   └── bootstrap.ts               # Application bootstrap
│
└── app.ts                         # Fastify app factory
```

### 2.3 Clean Architecture Layers

```
┌──────────────────────────────────────────────────────────────────────┐
│                        PRESENTATION LAYER                             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │ Controllers │  │    DTOs     │  │  Validators │  │   Routes    │ │
│  │ (Fastify)   │  │ (Zod/Types) │  │   (Zod)     │  │  (Wiring)   │ │
│  └──────┬──────┘  └─────────────┘  └─────────────┘  └─────────────┘ │
└───────┬──────────────────────────────────────────────────────────────┘
        │ HTTP / WebSocket
        ▼
┌──────────────────────────────────────────────────────────────────────┐
│                      APPLICATION LAYER                                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │   Commands  │  │   Queries   │  │    Events   │  │   DTOs      │ │
│  │  (Write)    │  │   (Read)    │  │  (Async)    │  │  (Mapping)  │ │
│  └──────┬──────┘  └──────┬──────┘  └─────────────┘  └─────────────┘ │
│         │                │                                           │
│         ▼                ▼                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │              Application Services (Use Cases)                 │   │
│  │         (Orchestrate domain objects, no business rules)       │   │
│  └──────────────────────────────┬───────────────────────────────┘   │
└─────────────────────────────────┼────────────────────────────────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        DOMAIN LAYER                                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │   Entities  │  │Value Objects│  │ Domain Svcs │  │   Events    │ │
│  │  (Business  │  │  (Immutable)│  │  (Pure Logic)│  │  (Facts)    │ │
│  │   Rules)    │  │             │  │             │  │             │ │
│  └──────┬──────┘  └─────────────┘  └─────────────┘  └─────────────┘ │
│         │                                                            │
│         ▼                                                            │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                      Repository Ports                         │   │
│  │  (Interfaces — define what, not how. Implemented by Infra)    │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────┬────────────────────────────────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     INFRASTRUCTURE LAYER                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │ Repositories│  │   Adapters  │  │  External   │  │   Queue     │ │
│  │  (Drizzle)  │  │(LLM/Storage)│  │    APIs     │  │ (BullMQ)    │ │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘ │
└──────────────────────────────────────────────────────────────────────┘

Dependency Rule: Outer layers depend on inner layers.
Inner layers know nothing about outer layers.
```

---

## Part 3: Refactoring Roadmap

### Phase 1: Foundation (Week 1-2)

#### 3.1.1 Create Core Types and Utilities

```typescript
// src/core/domain/result.ts
export type Result<T, E = Error> = 
  | { ok: true; value: T }
  | { ok: false; error: E };

export const Result = {
  ok: <T>(value: T): Result<T, never> => ({ ok: true, value }),
  err: <E>(error: E): Result<never, E> => ({ ok: false, error }),
};
```

#### 3.1.2 Define Ports (Interfaces)

```typescript
// src/core/ports/llm.port.ts
export interface LlmPort {
  complete(params: CompletionRequest): Promise<Result<CompletionResponse, LlmError>>;
  completeJSON<T>(params: JSONCompletionRequest<T>): Promise<Result<T, LlmError>>;
}

// src/core/ports/logger.port.ts  
export interface LoggerPort {
  info(msg: string, meta?: Record<string, unknown>): void;
  error(msg: string, error: Error, meta?: Record<string, unknown>): void;
  debug(msg: string, meta?: Record<string, unknown>): void;
}

// src/core/ports/repository.port.ts
export interface RepositoryPort<T, ID> {
  findById(id: ID): Promise<Result<T, NotFoundError>>;
  save(entity: T): Promise<Result<void, PersistenceError>>;
  delete(id: ID): Promise<Result<void, PersistenceError>>;
}
```

#### 3.1.3 Implement Adapters

```typescript
// src/shared/ai/grok.adapter.ts
export class GrokAdapter implements LlmPort {
  constructor(
    private readonly config: GrokConfig,
    private readonly logger: LoggerPort
  ) {}

  async complete(params: CompletionRequest): Promise<Result<CompletionResponse, LlmError>> {
    // Implementation using xAI API
  }
}

// src/shared/persistence/drizzle/base.repository.ts
export abstract class DrizzleRepository<T, ID> implements RepositoryPort<T, ID> {
  constructor(
    protected readonly db: DrizzleDatabase,
    protected readonly mapper: EntityMapper<T, ID>
  ) {}

  // Shared implementation
}
```

### Phase 2: First Module — Project (Week 3)

#### 3.2.1 Domain Layer

```typescript
// src/modules/project/domain/project.entity.ts
export class Project {
  private constructor(
    public readonly id: ProjectId,
    public readonly userId: UserId,
    private name: ProjectName,
    private description: Description,
    private type: ProjectType,
    private status: ProjectStatus,
    private readonly createdAt: Date,
    private updatedAt: Date
  ) {}

  static create(props: CreateProjectProps): Result<Project, ValidationError> {
    // Factory with validation
  }

  updateName(name: ProjectName): Result<void, ValidationError> {
    // Domain logic
  }

  // Getters for private fields
}

// src/modules/project/domain/project.repository.port.ts
export interface ProjectRepositoryPort extends RepositoryPort<Project, ProjectId> {
  findByUserId(userId: UserId): Promise<Project[]>;
  findByNameAndUser(name: string, userId: UserId): Promise<Project | null>;
}
```

#### 3.2.2 Application Layer

```typescript
// src/modules/project/application/commands/create-project.command.ts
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
    const id = this.idProvider.generate();
    const project = Project.create({ id, ...command });
    
    if (!project.ok) return project;
    
    const saved = await this.projectRepo.save(project.value);
    
    if (!saved.ok) return saved;
    
    this.logger.info('Project created', { projectId: id });
    return Result.ok(project.value);
  }
}
```

#### 3.2.3 Infrastructure Layer

```typescript
// src/modules/project/infrastructure/project.repository.ts
export class ProjectRepository extends DrizzleRepository<Project, ProjectId> 
  implements ProjectRepositoryPort {
  
  constructor(db: DrizzleDatabase) {
    super(db, new ProjectMapper());
  }

  async findByUserId(userId: UserId): Promise<Project[]> {
    const rows = await this.db
      .select()
      .from(projects)
      .where(eq(projects.userId, userId.value));
    
    return rows.map(row => this.mapper.toDomain(row));
  }
}

// src/modules/project/infrastructure/project.mapper.ts
export class ProjectMapper implements EntityMapper<Project, ProjectRow> {
  toDomain(row: ProjectRow): Project {
    return Project.reconstitute({
      id: new ProjectId(row.id),
      userId: new UserId(row.userId),
      name: new ProjectName(row.name),
      // ...
    });
  }

  toPersistence(project: Project): ProjectRow {
    return {
      id: project.id.value,
      userId: project.userId.value,
      name: project.getName().value,
      // ...
    };
  }
}
```

#### 3.2.4 Presentation Layer

```typescript
// src/modules/project/presentation/project.controller.ts
export class ProjectController {
  constructor(
    private readonly createHandler: CreateProjectHandler,
    private readonly listHandler: ListProjectsHandler,
    private readonly getHandler: GetProjectHandler
  ) {}

  async registerRoutes(app: FastifyInstance): Promise<void> {
    app.post('/projects', async (request, reply) => {
      const dto = CreateProjectDto.parse(request.body);
      const result = await this.createHandler.execute({
        userId: request.jwtUser.id,
        ...dto
      });

      if (!result.ok) {
        return reply.status(400).send({ error: result.error.message });
      }

      return reply.status(201).send({ 
        success: true, 
        data: ProjectDto.fromDomain(result.value) 
      });
    });

    // Other routes...
  }
}
```

### Phase 3: Migrate Remaining Modules (Week 4-6)

Follow the same pattern for:
1. **Source** module — Document management
2. **Entity** module — Character/entity domain + enrichment service
3. **Narrative** module — Points, threads, hierarchy
4. **Pipeline** module — Job orchestration + stages
5. **ImageGeneration** module — Prompt building + generation

### Phase 4: Extract Shared Services (Week 7)

```typescript
// src/shared/ai/llm.factory.ts — Strategy pattern
export class LlmFactory {
  create(provider: 'grok' | 'anthropic' | 'openai'): LlmPort {
    switch (provider) {
      case 'grok': return new GrokAdapter(config.grok);
      case 'anthropic': return new AnthropicAdapter(config.anthropic);
      // ...
    }
  }
}

// src/shared/queue/bullmq.adapter.ts
export class BullmqAdapter implements JobQueuePort {
  constructor(private readonly queue: Queue) {}
  
  async enqueue<T>(job: JobRequest<T>): Promise<JobId> {
    const bullJob = await this.queue.add(job.name, job.payload);
    return new JobId(bullJob.id!);
  }
}
```

### Phase 5: Composition and DI (Week 8)

```typescript
// src/composition/container.ts
export class Container {
  private readonly registrations = new Map<symbol, unknown>();

  register<T>(token: symbol, implementation: T): void {
    this.registrations.set(token, implementation);
  }

  resolve<T>(token: symbol): T {
    const impl = this.registrations.get(token);
    if (!impl) throw new Error(`No registration for ${token.toString()}`);
    return impl as T;
  }
}

// src/composition/modules.ts
export function registerModules(container: Container): void {
  // Infrastructure
  container.register(Tokens.Db, createDrizzleClient());
  container.register(Tokens.Logger, new PinoLogger());
  container.register(Tokens.Llm, new GrokAdapter(config.grok, container.resolve(Tokens.Logger)));
  container.register(Tokens.Queue, new BullmqAdapter(createQueue()));

  // Repositories
  container.register(Tokens.ProjectRepository, new ProjectRepository(
    container.resolve(Tokens.Db)
  ));

  // Handlers
  container.register(Tokens.CreateProjectHandler, new CreateProjectHandler(
    container.resolve(Tokens.ProjectRepository),
    container.resolve(Tokens.Logger),
    container.resolve(Tokens.IdProvider)
  ));

  // Controllers
  container.register(Tokens.ProjectController, new ProjectController(
    container.resolve(Tokens.CreateProjectHandler),
    // ...
  ));
}
```

---

## Part 4: Module Specifications

### 4.1 Project Module (Foundation)

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Project lifecycle, user association, metadata |
| **Aggregates** | Project (root) |
| **Domain Events** | ProjectCreated, ProjectUpdated, ProjectArchived |
| **Commands** | CreateProject, UpdateProject, DeleteProject, ArchiveProject |
| **Queries** | GetProject, ListUserProjects |

### 4.2 Source Module

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Document storage, versioning, format detection |
| **Aggregates** | Source (root), SourceVersion |
| **Domain Services** | ScriptParser (format detection, scene extraction) |
| **Commands** | CreateSource, UpdateSourceText, CreateVersion, RevertVersion |
| **Queries** | GetSource, ListSourceVersions, GetSourceText |

### 4.3 Entity Module

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Entity management, enrichment, field storage |
| **Aggregates** | Entity (root), EntityField, EntityAlias |
| **Domain Services** | EnrichmentService (orchestrates LLM calls) |
| **Commands** | CreateEntity, UpdateEntity, EnrichEntity, MergeEntities |
| **Queries** | GetEntity, ListSourceEntities, SearchEntities |

### 4.4 Pipeline Module

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Job orchestration, stage management, progress tracking |
| **Aggregates** | PipelineJob (root) |
| **Domain Services** | PipelineOrchestrator, StageRunner |
| **Stages** | Ingest, ExtractEntities, ExtractPoints, Enrich, BuildWorld, Threading, Glyphing |
| **Commands** | StartBootstrap, ConfirmEntities, RerunStages, CancelJob |
| **Queries** | GetJobStatus, GetJobProgress, ListRecentJobs |

### 4.5 Image Generation Module

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Image prompt building, generation, storage |
| **Aggregates** | ImageRequest (root), GeneratedImage |
| **Domain Services** | PromptBuilder (glyph or natural language), ImageGenerator |
| **Commands** | GeneratePortrait, GenerateSceneFrame, GenerateCover, RegenerateImages |
| **Queries** | GetEntityImages, GetGenerationStatus |

### 4.6 Glyph System Module (Shared Domain)

| Aspect | Specification |
|--------|---------------|
| **Responsibility** | Glyph DSL parsing, compilation, library management |
| **Value Objects** | Glyph, GlyphChain, GlyphLibrary |
| **Domain Services** | GlyphCompiler, PromptAssembler |
| **Commands** | CompileGlyphPrompt, ExtendLibrary |

---

## Part 5: Testing Strategy

### 5.1 Test Pyramid

```
                    ▲
                   / \
                  / E2E \        (Few tests: full HTTP flow)
                 /─────────\
                /  Integration \   (Some tests: adapter integration)
               /─────────────────\
              /     Unit Tests     \  (Many tests: domain logic)
             /─────────────────────────\

Domain Layer: 100% unit test coverage (pure logic, no mocks needed)
Application:   Unit tests with mocked repositories
Infrastructure: Integration tests with real DB/APIs
Presentation:   E2E tests with full stack
```

### 5.2 Example Test

```typescript
// modules/project/domain/project.entity.test.ts
describe('Project', () => {
  it('should not allow empty names', () => {
    const result = Project.create({
      id: new ProjectId('test'),
      userId: new UserId('user1'),
      name: new ProjectName(''),
      // ...
    });

    expect(result.ok).toBe(false);
    expect(result.error).toBeInstanceOf(ValidationError);
  });

  it('should archive and prevent modifications', () => {
    const project = Project.create(/* valid props */).value;
    project.archive();
    
    const update = project.updateName(new ProjectName('New Name'));
    
    expect(update.ok).toBe(false);
  });
});
```

---

## Part 6: Migration Checklist

### Pre-Migration
- [ ] Set up dependency injection container
- [ ] Create core ports and base classes
- [ ] Implement shared adapters (Drizzle, Grok, BullMQ)

### Per Module Migration
- [ ] Define domain entities and value objects
- [ ] Define repository ports
- [ ] Implement repository adapters
- [ ] Write domain unit tests
- [ ] Implement application handlers
- [ ] Write application tests
- [ ] Implement controller + DTOs
- [ ] Wire into container
- [ ] Update routes to use new controller
- [ ] Remove old route implementation
- [ ] Verify E2E tests pass

### Post-Migration
- [ ] Remove legacy `context_engine` monolith
- [ ] Remove legacy `routes` folder
- [ ] Archive old services
- [ ] Update documentation
- [ ] Performance benchmark
- [ ] Deploy to staging

---

## Part 7: Benefits Summary

| Current State | Target State |
|---------------|--------------|
| Routes with business logic | Thin controllers, rich domain |
| Direct DB access everywhere | Repository pattern, testable |
| Hardcoded external services | Pluggable adapters |
| Monolithic context_engine | Siloed feature modules |
| Global singletons | Dependency injection |
| Difficult to test | 100% domain testability |
| Schema changes ripple | Isolated in repositories |
| Cannot scale horizontally | Microservices-ready |
| No API versioning | DTOs enable versioning |
| Tight coupling | Loose coupling, high cohesion |

---

## Appendix A: File Mapping (Current → Target)

| Current | Target Module | New Location |
|---------|--------------|--------------|
| `src/routes/projects.ts` | project | `src/modules/project/presentation/project.controller.ts` |
| `src/routes/entities.ts` | entity | `src/modules/entity/presentation/entity.controller.ts` |
| `src/routes/pipeline.ts` | pipeline | `src/modules/pipeline/presentation/pipeline.controller.ts` |
| `src/jobs/bootstrap.ts` | pipeline | `src/modules/pipeline/application/stages/*.ts` |
| `src/context_engine/extraction/*` | source, entity | Split across modules |
| `src/context_engine/enrichment/*` | entity | `src/modules/entity/domain/enrichment.service.ts` |
| `src/context_engine/glyphs/*` | glyph-system | `src/modules/glyph-system/domain/*.ts` |
| `src/services/image-generator.ts` | image-generation | `src/modules/image-generation/application/*.ts` |
| `src/api/grok.ts` | shared/ai | `src/shared/ai/grok.adapter.ts` |

---

**End of Audit Report**
