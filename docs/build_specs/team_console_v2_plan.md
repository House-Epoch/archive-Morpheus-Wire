# Admin Console v2 — Plan Presentation

## Sidebar Navigation (7 items, flat)

```
┌─────────────────────────────┐
│  Admin Console               │
│                             │
│  ⚡ System Health            │
│  📁 Projects                 │
│  🛡️ Staff                    │
│  👥 Members                  │
│  💰 Costs                    │
│  📰 News & Posts             │
│  📋 Operations Log           │
│                             │
│  [Back to Studio]           │
└─────────────────────────────┘
```

---

## 1. System Health

**What you see:**

```
┌──────────────────────────────────────────────────────────────┐
│  System Health                                     [Refresh] │
├──────────────────────────────────────────────────────────────┤
│  SERVICES          STATUS     LAST CHECKED                   │
│  ─────────────────────────────────────────────               │
│  Web Gateway       🟢 Green   14s ago                        │
│  Worker Fleet      🟡 Yellow  2m ago (2 stale)               │
│  Replicate API     🟢 Green   18s ago                        │
│  Supabase DB       🟢 Green   12s ago                        │
│  Supabase Storage  🟢 Green   12s ago                        │
├──────────────────────────────────────────────────────────────┤
│  WORKER FLEET                                                │
│  ─────────────────────────────────────────────────────────   │
│  WORKER NAME              HOST       VERSION   PROJECT       │
│  worker:da4d...bcc4c:20   a1bea00b   2a3b599   Gambit       │
│  worker:7bd7...9cd4:20    95aa4192   2a3b599   —             │
│  worker:4cd3...e921:20    a980421e   c80e00a   —  [STALE]   │
├──────────────────────────────────────────────────────────────┤
│  QUEUE                                                       │
│  ─────────────────────────────────────────────────────────   │
│  Running: 1    Queued: 0    Stuck (>10min): 1                │
│                                                              │
│  JOB KEY           PROJECT    PHASE   PROGRESS   AGE        │
│  video_generation  Gambit     6       75%        18m  [STOP]│
├──────────────────────────────────────────────────────────────┤
│  ERROR RATE (last 24h)                                       │
│  ─────────────────────────────────────────────────────────   │
│  PHASE          ERRORS   LAST ERROR                          │
│  video_gen      4        4h ago — project_relative_path     │
│  ref_build      1        6h ago — missing graph             │
├──────────────────────────────────────────────────────────────┤
│  INFRASTRUCTURE (Railway)                                    │
│  ─────────────────────────────────────────────────────────   │
│  SERVICE     CPU     MEM     DISK    LAST RESTART           │
│  web         12%     340MB   1.2GB   2d ago                 │
│  worker      87%     1.8GB   4.1GB   14h ago                │
└──────────────────────────────────────────────────────────────┘
```

**Operations you can perform:**
- **Refresh** — Pull latest heartbeats, job states, Railway metrics
- **Stop Job** — Send cancel signal to a running job
- **View Worker** — Jump to Operations Log filtered by that worker
- **View Project** — Jump to Projects tab with that project selected

---

## 2. Projects

**What you see (list view):**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Projects                                          [Search] [Filter ▼]  │
├──────────────────────────────────────────────────────────────────────────┤
│  PROJECT        CREATOR                    STATUS        PROGRESS  LAST  │
│  ─────────────────────────────────────────────────────────────────────   │
│  Gambit         thrivingnik@gmail.com      generating_v  75%      2m    │
│  Interknotted   thrivingnik@gmail.com      error          86%      4h    │
│  The Orchids..  thrivingnik@gmail.com      skeleton_rev   29%      1d    │
│                                                                             │
│  [View] [Logs] [Stop]     [View] [Retry] [Ticket]     [View] [Logs]     │
└──────────────────────────────────────────────────────────────────────────┘
```

**Operations you can perform on list:**
- **Search** — Filter by project name
- **Filter** — By status (running, error, complete, draft, etc.)
- **View** — Open project detail
- **Logs** — Jump to Operations Log filtered by project
- **Stop** — Cancel running job
- **Retry** — Requeue failed job

**What you see (project detail):**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  ← Back to Projects                                                      │
│  Gambit                                    Status: generating_video      │
│  thrivingnik@gmail.com                     Progress: 75%                │
│  Created: 2026-05-09                       Phase: 6 (Video)             │
│                                                                             │
│  [1] [2] [3] [4] [5] [6▶] [7]   ← Phase strip                           │
│                                                                             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │ cast_mei    │  │ f_001       │  │ f_002       │  │ f_003       │    │
│  │ [thumbnail] │  │ [thumbnail] │  │ [thumbnail] │  │ [thumbnail] │    │
│  │ cast        │  │ frame       │  │ frame       │  │ frame       │    │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘    │
│                                                                             │
│  Filter: [All ▼]  Sort: [Newest ▼]                                       │
│                                                                             │
│  ASSET GALLERY (62 items)                                                │
│                                                                             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐                       │
│  │ [img]       │  │ [img]       │  │ [img]       │                       │
│  │ f_014.png   │  │ f_015.png   │  │ f_016.png   │                       │
│  │ 6 KB        │  │ 6 KB        │  │ 6 KB        │                       │
│  └─────────────┘  └─────────────┘  └─────────────┘                       │
│                                                                             │
│  ─────────────────────────────────────────────────────────────────────   │
│                                                                             │
│  JOB LOG                                                                  │
│  TIME              JOB KEY            STATUS     WORKER        DURATION   │
│  20:49:00          video_generation   running    da4d...       18m        │
│  06:31:45          frame_generation   complete   7bd7...       26m        │
│  05:55:10          preproduction      complete   1af0...       3m         │
│                                                                             │
│  ─────────────────────────────────────────────────────────────────────   │
│                                                                             │
│  EVENT LOG                                                                │
│  TIME              LEVEL     EVENT                    MESSAGE             │
│  20:49:00          info      job_started              video_generation    │
│                                                                             │
│  ─────────────────────────────────────────────────────────────────────   │
│                                                                             │
│  RAW LOGS (last failed job)                                               │
│  ┌──────────────────────────────────────────────────────────────────┐    │
│  │ [18:26:21] WARN: Phase 6 blocked: video_clips_incomplete        │    │
│  │ [18:26:21] WARN: 0/53 clips generated...                        │    │
│  └──────────────────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────────────┘
```

**Operations you can perform on detail:**
- **Click thumbnail** — Open lightbox with full-size image + download link
- **Filter gallery** — By asset kind (cast, frame, clip, prop)
- **Sort gallery** — Newest, oldest, alphabetical
- **Stop job** — Cancel the current running job
- **Retry job** — Requeue the last failed job
- **View full log** — Jump to Operations Log filtered by project

---

## 3. Staff

**What you see:**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Staff                                             [+ Add Staff]         │
├──────────────────────────────────────────────────────────────────────────┤
│  EMAIL                  ROLE         PERMISSIONS           EXPIRES      │
│  ─────────────────────────────────────────────────────────────────────   │
│  thrivingnik@gmail.com  super_admin  [all]                 Never        │
│  nikoles@houseepoch..   admin        view_dir, manage_mem  Never        │
│  jane@houseepoch.com    promoter     front_house, advert   Never        │
│                                                                             │
│  [Edit ▼] [Revoke]          [Edit ▼] [Revoke]          [Edit ▼] [Revoke]│
├──────────────────────────────────────────────────────────────────────────┤
│  PERMISSION AUDIT LOG                                                    │
│  TIME              ACTOR              TARGET            ACTION             │
│  2026-05-09 14:32  thrivingnik@g..    nikoles@house..   role: admin→super │
└──────────────────────────────────────────────────────────────────────────┘
```

**Who appears here:** Roles `super_admin`, `admin`, `promoter` only.

**Operations you can perform:**
- **Add Staff** — Enter email, select role (admin/promoter), assign permissions, set expiry
- **Edit** — Change role, toggle individual permissions, extend expiry
- **Revoke** — Remove staff access immediately
- **View audit** — Scroll through permission changes

---

## 4. Members

**What you see:**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Members                                           [+ Grant Access]      │
├──────────────────────────────────────────────────────────────────────────┤
│  EMAIL                  ROLE      GRANTED BY     EXPIRES    PROJECTS    │
│  ─────────────────────────────────────────────────────────────────────   │
│  user1@gmail.com        beta_user thrivingnik@g.. 2026-06-09  3          │
│  user2@gmail.com        trial     thrivingnik@g.. 2026-05-16  1          │
│  user3@gmail.com        basic     nikoles@house.. Never       7          │
│                                                                             │
│  [Edit ▼] [Revoke]          [Edit ▼] [Revoke]          [Edit ▼] [Revoke]│
├──────────────────────────────────────────────────────────────────────────┤
│  ACCESS REQUESTS (beta signups)                                          │
│  EMAIL                  COMPANY   INTEREST       REQUESTED    ACTIONS     │
│  ─────────────────────────────────────────────────────────────────────   │
│  dev@studio.com         Studio X  Production     2026-05-08   [Grant]    │
└──────────────────────────────────────────────────────────────────────────┘
```

**Who appears here:** Roles `basic`, `beta_user`, `premium`, `member`, `trial`. Everyone who is NOT staff.

**Operations you can perform:**
- **Grant Access** — Create or upgrade a user's access grant (role, expiry, permissions)
- **Edit** — Change role, extend expiry, adjust permissions
- **Revoke** — Remove access
- **Grant Request** — Convert a beta signup into an approved member
- **Filter** — By role, expiry status, project count

---

## 5. Costs

**What you see (top overview):**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Costs                                             [Export CSV]          │
├──────────────────────────────────────────────────────────────────────────┤
│  PERIOD: [May 2026 ▼]                                                    │
├──────────────────────────────────────────────────────────────────────────┤
│  EXTERNAL API SPEND BY SOURCE                                             │
│  ─────────────────────────────────────────────────────────────────────   │
│  SOURCE           CALLS      COST     % OF TOTAL                          │
│  Replicate API    124        $105.40  69%                                 │
│  xAI API          89         $34.40   23%                                 │
│  ElevenLabs API   12         $4.20    3%                                  │
│  Supabase Storage 2,400      $2.10    1%                                  │
│  ─────────────────────────────────────────────────────────────────────   │
│  PER-MODEL BREAKDOWN                                                      │
│  ─────────────────────────────────────────────────────────────────────   │
│  MODEL                    SOURCE        CALLS   AVG COST   TOTAL         │
│  xai/grok-imagine-r2v     Replicate     124     $0.85      $105.40       │
│  google/nano-banana-2     Replicate     49      $0.12      $5.88         │
│  prunaai/p-image          Replicate     21      $0.08      $1.68         │
│  grok-imagine             xAI           89      $0.39      $34.40        │
│  eleven-multilingual      ElevenLabs    12      $0.35      $4.20         │
├──────────────────────────────────────────────────────────────────────────┤
│  TEAM ROLLUP: $152.58 | Projected $420 | Budget $500                     │
├──────────────────────────────────────────────────────────────────────────┤
│  PROJECT           FRAMES  CLIPS  REPLICATE  XAI    ELEVEN   INFRA  TTL  │
│  ─────────────────────────────────────────────────────────────────────   │
│  Gambit            62      0      $45.20     $12.30  $0       $8.40  $66  │
│  Interknotted      71      38     $89.50     $22.10  $4.20    $12.10 $128 │
│  The Orchids..     49      0      $0         $0      $0       $2.10   $2   │
├──────────────────────────────────────────────────────────────────────────┤
│  INFRASTRUCTURE                                                           │
│  SERVICE     HOURS   CPU-HRS   MEM-HRS   COST                            │
│  ─────────────────────────────────────────────────────────────────────   │
│  web         720     14.4      240       $4.20                           │
│  worker      720     280.8     1,440     $38.40                          │
└──────────────────────────────────────────────────────────────────────────┘
```

**Operations you can perform:**
- **Period selector** — Switch month (May 2026, April 2026, etc.)
- **Sort columns** — Click any column header
- **Export CSV** — Download full cost breakdown
- **View project** — Click project name to jump to Projects detail
- **View model** — Click model name to filter project table to projects using that model

---

## 6. News & Posts

**What you see (list):**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  News & Posts                                      [+ New Post]          │
├──────────────────────────────────────────────────────────────────────────┤
│  TITLE                  AUTHOR           STATUS       PUBLISHED          │
│  ─────────────────────────────────────────────────────────────────────   │
│  May Release Notes      thrivingnik@g..  Published   2026-05-01         │
│  Beta Access Update     thrivingnik@g..  Draft       —                  │
│  System Maintenance     thrivingnik@g..  Scheduled   2026-05-12         │
│                                                                             │
│  [Edit] [Preview] [Archive]   [Edit] [Preview] [Publish]                 │
└──────────────────────────────────────────────────────────────────────────┘
```

**What you see (editor):**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  ← Back to Posts                                                         │
│  Title: [May Release Notes                          ]                   │
│  Slug:  [may-release-notes                          ]                   │
│  Category: [Release Notes ▼]                                             │
│  Status: [Draft ▼]  Scheduled: [____-__-__ __:__]                       │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────┐    │
│  │  B    I    Title ▼   Subtitle ▼   Body ▼   • Bullets   ⧉ Embed │    │
│  ├──────────────────────────────────────────────────────────────────┤    │
│  │                                                                  │    │
│  │  New features this month                                         │    │
│  │                                                                  │    │
│  │  • Video generation is now live                                  │    │
│  │  • Frame review gate added                                       │    │
│  │                                                                  │    │
│  │  [embed: https://www.youtube.com/watch?v=...]                    │    │
│  │                                                                  │    │
│  └──────────────────────────────────────────────────────────────────┘    │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────┐    │
│  │  LIVE PREVIEW                                                    │    │
│  │                                                                  │    │
│  │  New features this month                                         │    │
│  │                                                                  │    │
│  │  • Video generation is now live                                  │    │
│  │  • Frame review gate added                                       │    │
│  │                                                                  │    │
│  │  [embedded video player]                                         │    │
│  │                                                                  │    │
│  └──────────────────────────────────────────────────────────────────┘    │
│                                                                             │
│                          [Save Draft] [Schedule] [Publish Now]           │
└──────────────────────────────────────────────────────────────────────────┘
```

**Editor behavior:**
- Uses the same font family as the studio (system-ui / Inter / whatever the app uses)
- **No raw markdown.** Formatting is applied via toolbar buttons:
  - **B** — Toggle bold on selection
  - **I** — Toggle italic on selection
  - **Title** — Apply H1 style to current paragraph
  - **Subtitle** — Apply H2 style to current paragraph
  - **Body** — Reset to body text
  - **• Bullets** — Toggle unordered list
  - **⧉ Embed** — Insert embed block (YouTube, Vimeo, or raw URL). Prompts for URL, validates, renders embed in preview.
- Live preview renders exactly as members will see it
- Content stored as structured JSON (not markdown) — array of blocks with type and content

**Operations you can perform:**
- **New Post** — Open editor
- **Edit** — Modify existing post
- **Preview** — See rendered post as members see it
- **Save Draft** — Store without publishing
- **Schedule** — Set future publish date
- **Publish Now** — Immediate publish
- **Archive** — Hide from public view but keep record
- **Delete** — Permanent removal

---

## 7. Operations Log

**What you see:**

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Operations Log                                    [Export] [Pause]      │
├──────────────────────────────────────────────────────────────────────────┤
│  Filters:                                                                 │
│  Project: [All ▼]     Level: [All ▼]     Type: [All ▼]                   │
│  Worker: [All ▼]      Search: [____________]  Time: [Last 24h ▼]         │
├──────────────────────────────────────────────────────────────────────────┤
│  TIME         PROJECT        TYPE      LEVEL   WORKER        MESSAGE     │
│  ─────────────────────────────────────────────────────────────────────   │
│  20:49:01     Gambit         job       info    da4d...      video_gen..  │
│  20:24:27     Pipeline Val.. job       error   da4d...      prerequisite │
│  19:58:25     EJ in Art..    job       error   4cd3...      missing graph│
│  18:31:54     Interknotted   job       error   4cd3...      0/53 clips   │
│  11:25:01     The Orchids..  system    warning worker       stuck: 613s │
│                                                                             │
│  [Load more...]                                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

**Operations you can perform:**
- **Filter by project** — Multi-select dropdown
- **Filter by level** — Error, warning, info
- **Filter by type** — Job, worker, system, user
- **Filter by worker** — Specific worker name
- **Search** — Full-text search on message field
- **Time range** — Last hour, 24h, 7d, custom
- **Export** — Download filtered results as CSV or JSON
- **Pause** — Stop live polling (auto-refreshes every 5s by default)
- **Load more** — Paginated, 500 rows per fetch

---

## Cross-Cutting Behavior

### Project linking
Everywhere a project name appears (System Health, Operations Log, Costs), clicking it opens the **Projects detail view** for that project. There is one project detail view. It is the same everywhere.

### Permission gating
All Admin Console endpoints require `admin`, `super_admin`, or `promoter` role. Lower-tier accounts cannot reach these pages. The API enforces this at the router level.

### Mobile
Tables are horizontally scrollable on narrow viewports. No separate mobile design.

---

## Approval

Check the boxes to approve scope:

- [x] System Health — worker fleet, service status, queue, error rate, infra
- [x] Projects — list + detail with phase strip, job log, event log
- [x] Staff — internal team table, permission audit log
- [x] Members — external users, access grants, beta signup requests
- [x] Costs — per-model + per-API source breakdown, project costs, infra, period selector
- [x] News & Posts — list, block editor with preset styles, live preview
- [x] Operations Log — unified filterable log (jobs/events/workers/system), export, search
- [x] Agent API — `POST /api/team/{team_id}/agent/query` for cross-table centralized search
- [x] Database migration — `news_posts` v2 block-editor table

**Built.** See `team_console_api.py` (new endpoints), `apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx` (v2 shell), and `apps/morpheus-studio/src/components/admin-console/*.tsx` (7 tabs). Migration at `supabase/migrations/20260509140000_news_posts_v2_block_editor.sql`.

---

*Plan version: 1.0*
*Date: 2026-05-09*
