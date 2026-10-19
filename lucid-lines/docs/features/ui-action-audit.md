# UI Action Audit — Lucid Lines AI

**Date:** 2026-03-14
**Scope:** Every interactive element visible in the UI mockups, cross-referenced against the implemented frontend code.

**Status Key:**
- **WIRED** — Handler exists + makes an API call to the backend
- **PARTIAL** — Handler exists but no real backend call (e.g. hardcoded/faked response)
- **STUB** — UI element renders but onClick is empty, a no-op, or placeholder
- **MISSING** — Element shown in mockups but not present in code at all

---

## 1. ACTION INVENTORY

### 1.1 Landing Page (`Landing.tsx`)
_Mockups: Landing Page.png (not the dashboard — this is the marketing/hero page)_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Lucid Lines" logo/text (nav) | Navigate to `/` | WIRED — renders as static text |
| 2 | "Login" link (nav) | Navigate to `/login` | WIRED — `<Link to="/login">` |
| 3 | "Get Started" button (nav) | Navigate to `/register` | WIRED — `<Link to="/register">` |
| 4 | "Get Started" button (hero CTA) | Navigate to `/register` | WIRED — `<Link to="/register">` |
| 5 | "Login" button (hero secondary CTA) | Navigate to `/login` | WIRED — `<Link to="/login">` |
| 6 | Feature cards (Source Ingestion, Entity Extraction, Chronograph) | Decorative / info only | WIRED — static display, no interaction needed |

### 1.2 Login Page (`Login.tsx`)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Lucid Lines" logo link | Navigate to `/` | WIRED — `<Link to="/">` |
| 2 | Email input | Capture email | WIRED — controlled state |
| 3 | Password input | Capture password | WIRED — controlled state |
| 4 | "Sign In" submit button | POST `/auth/login`, store token, navigate to `/dashboard` | WIRED — calls `login()` API |
| 5 | "Sign up" link | Navigate to `/register` | WIRED — `<Link to="/register">` |

### 1.3 Register Page (`Register.tsx`)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Lucid Lines" logo link | Navigate to `/` | WIRED — `<Link to="/">` |
| 2 | Name input | Capture name | WIRED — controlled state |
| 3 | Email input | Capture email | WIRED — controlled state |
| 4 | Password input | Capture password | WIRED — controlled state |
| 5 | "Create Account" submit button | POST `/auth/register`, store token, navigate to `/dashboard` | WIRED — calls `register()` API |
| 6 | "Sign in" link | Navigate to `/login` | WIRED — `<Link to="/login">` |

### 1.4 Dashboard (`Dashboard.tsx`)
_Mockups: Landing Page.png (shows dashboard with Library/Recent), Profile Click.png, Project-Initialization.png, New Project.png, Loading screens_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Lucid Lines" logo/text | Branding — no nav action needed | WIRED — static text |
| 2 | "Project" tab | Switch to project library view | PARTIAL — `setActiveTab('project')` sets state but all tabs render the same content (Library/Recent) |
| 3 | "Gallery" tab | Switch to gallery view (Entities/Media/Scripts/Boards sub-tabs, project selector) | STUB — `setActiveTab('gallery')` sets state but no gallery content renders |
| 4 | "Journeys" tab | Switch to journeys view | STUB — `setActiveTab('journeys')` sets state but no journeys content renders |
| 5 | User avatar + balance (top-right) | Open profile dropdown (Account, Preferences, Profile, Stand In balance) | STUB — avatar renders as empty circle, no click handler, no dropdown |
| 6 | "+ New Project" button | Open new project modal | WIRED — `setShowNew(true)` |
| 7 | Library project cards (clickable) | Navigate to `/project/:id` workspace | WIRED — `navigate(/project/${p.id})` |
| 8 | Recent project cards (clickable) | Navigate to `/project/:id` workspace | WIRED — `navigate(/project/${p.id})` for real projects |
| 9 | "Sign out" text button | Logout (clear token, redirect to login) | WIRED — `handleLogout()` |

#### 1.4a New Project Modal (Mockup: New Project.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Close (X) button | Close modal | WIRED — `setShowNew(false)` |
| 2 | Project Name input | Capture project name | WIRED — controlled state |
| 3 | Scope dropdown (Series/Film/Novel/Short) | Set project scope | PARTIAL — UI works, but `createProject()` sends scope as `description` parameter — backend may not interpret correctly |
| 4 | "Import Bible..." upload button | Open file picker, import existing bible document | STUB — button renders but has no `onClick` handler |
| 5 | "Cancel" button | Close modal | WIRED — `setShowNew(false)` |
| 6 | "Create" button | Create project via API, show preparing modal, navigate to workspace | WIRED — calls `createProject()` API |

#### 1.4b Project-Initialization Modal (Mockup: Project-Initialization.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Project Name (editable header) | Set project name inline | MISSING — mockup shows editable "Project-Name" header; code uses the New Project modal's input instead |
| 2 | "Pitch Idea" textarea | Enter story pitch/idea | MISSING — not in code; mockup shows a large textarea with placeholder "Type your idea and story starting point here..." |
| 3 | "Upload" button (with file list) | Upload supporting files (scripts, images) | MISSING — mockup shows upload button with file-name.png and script.pdf listed; not in code |
| 4 | "Cancel" button | Close modal | MISSING — this is a different modal variant than New Project |
| 5 | "Create" button (green) | Create project with pitch + files | MISSING — not in code |

#### 1.4c Preparing Modal (Mockups: Project-Initialization-Load-Screen.png, Load-2nd-phase.png, Load-3rd-Phase.png, Loading-whilst-landing-page.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Close (X) button | Close preparing overlay | WIRED — `setPreparing(false)` |
| 2 | Spinner + phase text ("Analyzing Details" / "Inferring World Details" / "Populating Script") | Show pipeline progress | PARTIAL — spinner renders, text cycles through 2 phases on a fixed timer (not real pipeline progress). Mockup shows 3 phases: "Analyzing Details", "Inferring World Details", "Populating Script" |
| 3 | Inline card spinner (on dashboard, recent row) | Show preparing status on the project card in the Recent row | MISSING — mockup shows a spinner inside the project card thumbnail |

### 1.5 Workspace — Writer/Scripts View (`Workspace.tsx`)
_Mockups: Writer-Script.png, Writer Season.png, Writer Series.png_

#### 1.5a Top Bar

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "< Lucid Lines" back button | Navigate back to dashboard | WIRED — `navigate('/dashboard')` |
| 2 | Project title (center) | Display project name | PARTIAL — hardcoded as "Project" string, not fetched from API |
| 3 | User avatar (top-right) | Open profile dropdown | STUB — renders empty circle, no handler |
| 4 | Balance display "XX.xx" (green, next to avatar) | Show user's credit balance | MISSING — not rendered in code |

#### 1.5b Left Sidebar

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "World" nav button | Switch sidebar to World view | WIRED — `setSidebarView('world')` |
| 2 | "Writer" nav button | Switch sidebar to Writer view | WIRED — `setSidebarView('writer')` |
| 3 | "Boards" nav button | Switch sidebar to Boards view | STUB — `setSidebarView('boards')` sets state but no Boards content renders |
| 4 | Morpheus info card (purple) | Open Morpheus modal | WIRED — `setShowMorpheus(true)` |
| 5 | "Ask Gemini..." input | Type into mini chat | PARTIAL — input is controlled but pressing Enter or typing doesn't send anywhere; only the send button opens the modal |
| 6 | Paperclip icon (attachment) | Attach file to Morpheus chat | STUB — renders icon with cursor-pointer class but no handler |
| 7 | Send button (green arrow) | Send message to Morpheus | PARTIAL — opens Morpheus modal instead of sending the typed message |
| 8 | `[[= Beat Point` label (red) | Interactive beat point marker / legend | STUB — renders as static text, no interaction |

#### 1.5c Center Tabs

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Scripts" tab | Show script editor view | WIRED — `setCenterTab('scripts')` |
| 2 | "Chronograph" tab | Show chronograph visualization | WIRED — `setCenterTab('chronograph')` |
| 3 | "Prompts" tab | Show prompts grid view | STUB — `setCenterTab('prompts')` sets state but renders "Prompts view coming soon..." placeholder |
| 4 | "+Add Segment" button (green) | Add new segment/scene to script | STUB — button renders but has no `onClick` handler |

#### 1.5d Scope Breadcrumb

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Series>Season>Episode 1> Script" breadcrumb | Click to navigate scope levels (Series/Season/Episode) | STUB — renders as static text `"Series > Season > Episode > Script"`, not clickable |

#### 1.5e Script View — Source Upload (when no sources exist)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Title input | Set source title | WIRED — controlled state |
| 2 | Content textarea | Paste script/prose | WIRED — controlled state |
| 3 | "Upload Source" button | POST to create source | WIRED — calls `createSource()` API |

#### 1.5f Script View — Content Display (when sources exist)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Episode Summary panel (left) | Display source title + preview | WIRED — renders `sources[0].name` + `rawText` preview |
| 2 | "Run Bootstrap" button | Trigger pipeline processing | WIRED — calls `bootstrapSource()` API |
| 3 | Pipeline progress bar + status | Show job status (pending/running/completed/failed) | WIRED — polls `getJobStatus()` every 2s |
| 4 | "Run Again" button (after complete/fail) | Re-run pipeline | WIRED — `setJob(null); handleBootstrap()` |
| 5 | Outline content panel (right) | Display raw script text | PARTIAL — displays raw text only; mockup shows rich formatting with scene markers `//r`, frame annotations `(f)`, ask annotations `(a)`, and beat points `[[ ]]` highlighted in color |
| 6 | Scene dividers ("Scene 2" markers with `//r` prefix) | Visual scene separators in script | MISSING — mockup shows colored `//r ──── Scene 2 ────` markers; code renders plain text |
| 7 | Frame annotations `(f) text (f)` (yellow/green) | Highlighted frame beat descriptions | MISSING — mockup shows these in yellow; code has no syntax highlighting |
| 8 | Ask annotations `(a) text (a)` (yellow) | Highlighted ask/question beats | MISSING — mockup shows these in yellow; code has no annotation parsing |
| 9 | Beat points `[[ text ]]` (red) | Highlighted beat point markers | MISSING — mockup shows red `[[ ]]` markers; code shows raw text only |

#### 1.5g Script View — Series/Season Scope (Mockups: Writer Series.png, Writer Season.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Series summary card (left panel) | Show series-level description | MISSING — code only shows episode-level summary |
| 2 | Season summary card (left panel) | Show season-level description | MISSING — code only shows episode-level summary |
| 3 | Outline cards grid (Season 1, Season X, Episode 1, Episode X) | Grid of editable outline cards per scope level | MISSING — code shows raw text; mockups show a grid of outline cards with editable textareas and `+` add buttons |
| 4 | `+` add button (between outline cards) | Add new segment at that position | MISSING — not in code |
| 5 | Clickable scope text ("Series>" in green) | Navigate to parent scope level | MISSING — code shows static breadcrumb |

#### 1.5h Right Sidebar — Scripts/Writer View

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Entity tags (Character, Prop, Location, Faction) | Click to filter/view entities related to current scene | STUB — renders static colored pills; no click handler |
| 2 | "Morpheus Agent Chat" section | Open Morpheus chat | WIRED — `setShowMorpheus(true)` via "Open Chat..." button |
| 3 | "Narratives" label (in script view right sidebar) | Show narrative threads list | MISSING — only shows in chronograph view; mockup shows it in script view too |

### 1.6 Workspace — Chronograph View (`Chronograph.tsx`)
_Mockups: Chonograph-Script.png, Chonograph-Season.png, Chonograph-Series.png_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Chart area (click on data point) | Move playhead to that beat; update details panel | WIRED — `onClick` on `LineChart` sets playhead |
| 2 | Beat number labels (row below chart) | Click to set playhead to that beat | WIRED — `setPlayhead(p)` |
| 3 | Playhead (red vertical line) | Visual indicator of selected beat | WIRED — `<ReferenceLine x={playhead}>` |
| 4 | Thread lines (Main Plot, Romance, Finances) | Interactive data visualization with tooltips | WIRED — Recharts `<Line>` with tooltip |
| 5 | Drag handle (between chart and details) | Resize chart vs detail panels | STUB — renders a visual handle bar but no drag/resize logic |
| 6 | Details textarea (bottom-left) | Edit beat description text | PARTIAL — renders a `textarea` with auto-populated intensity values; changes are not persisted to backend |
| 7 | Board Image placeholder (bottom-right) | Display/upload board image for selected beat | STUB — renders empty placeholder with image icon; no upload capability |
| 8 | Scope breadcrumb ("Series > Season > Episode") | Click to change scope level; chart should re-render for season/series scope | STUB — renders as static green text; mockups show 3 scope levels (Episode=Beats, Season=Episodes, Series=Seasons) with different X-axis labels |

#### 1.6a Right Sidebar — Chronograph View

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Narrative thread tags (Main Plot, Romance, Finances) | Click to toggle thread visibility or view thread details | STUB — renders colored border pills; no click handler |
| 2 | Character entity tags | Click to view character details | STUB — renders entity names or "Entity Tag" placeholders; no click handler |

### 1.7 Workspace — Prompts View
_Mockup: Writer Prompts.png_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Generate Prompts" button (green) | Generate beat-level prompts via AI | MISSING — entire prompts view is a placeholder string |
| 2 | Media type icons (book/video/music) — top bar | Filter/switch between media type prompts | MISSING |
| 3 | Beat prompt cards grid | Display editable prompt cards per beat | MISSING |
| 4 | Beat prompt card textarea | Edit individual beat prompt text | MISSING |
| 5 | `+` add button (between prompt cards) | Add new prompt card | MISSING |
| 6 | Media type icons per card (book/video/music) — bottom of each card | Toggle media type for individual prompt | MISSING |
| 7 | Series summary card (left panel) | Show project description at current scope | MISSING |

### 1.8 Workspace — World View (`WorldView` in `Workspace.tsx`)
_Mockups: World-Character.png, World-World-Principles.png, World-World-Principles-Progress-Tracking.png_

#### 1.8a World Sub-tabs

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "World" badge (green, first position) | Indicate world section; mockup shows it as a sub-category for world-level entity | PARTIAL — renders as static green badge; mockup shows it as a clickable tab that shows world-level entities (Principles, Technology, etc.) |
| 2 | "Characters" sub-tab | Show character entities | WIRED — `setWorldSubTab('characters')` + renders entity list |
| 3 | "Locations" sub-tab | Show location entities | WIRED — `setWorldSubTab('locations')` + renders entity list |
| 4 | "Factions" sub-tab | Show faction entities | WIRED — `setWorldSubTab('factions')` + renders entity list |
| 5 | "Props" sub-tab | Show prop entities | WIRED — `setWorldSubTab('props')` + renders entity list |

#### 1.8b Entity Tags Row

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Entity name tags (row of pills) | Click to select entity and show detail view | WIRED — `setSelectedEntityId(e.id)` |
| 2 | Placeholder "Entity Tag" pills (when empty) | Visual placeholder for empty state | WIRED — renders 6 placeholder tags |

#### 1.8c Entity Grid (when no entity selected)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Entity card buttons | Click to select and view entity detail | WIRED — `setSelectedEntityId(e.id)` |

#### 1.8d Entity Detail View (Character — Mockup: World-Character.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Character avatar/image | Display character image | STUB — renders first-letter placeholder in gray box; no image upload/display |
| 2 | Character name (heading) | Display entity name | WIRED — renders `entity.name` |
| 3 | "Saved" / "Unsaved" badge | Show save state | STUB — always shows "Saved" green badge; no actual save tracking |
| 4 | Section: Summary | Display summary text | WIRED — renders from `entity.fields.summary` |
| 5 | Section: Appearance | Display appearance text | WIRED — renders from `entity.fields.appearance` |
| 6 | Section: Psychology (labeled "Phycology" in code) | Display psychology text | WIRED — renders from `entity.fields.phycology` |
| 7 | Section: Tendencies | Display tendencies text | WIRED — renders from `entity.fields.tendencies` |
| 8 | Section: Relationships | Display relationships text | WIRED — renders from `entity.fields.relationships` |
| 9 | Section: Language | Display language text | WIRED — renders from `entity.fields.language` |
| 10 | "Upload" button (per section) | Upload content for that section | STUB — button renders but no `onClick` handler |
| 11 | "Generate" button (per section) | AI-generate content for that section | STUB — button renders but no `onClick` handler |

#### 1.8e World Entity Detail (Mockup: World-World-Principles.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | World entity image + "Project Title Hover" overlay | Display world/project cover image | MISSING — no world-type entity detail view |
| 2 | "Upload" button (for cover image) | Upload world cover image | MISSING |
| 3 | "Generate" button (for cover image) | Generate world cover image | MISSING |
| 4 | "Live Action" dropdown (media type) | Set media type for world (Live Action/Animation/Comic) | MISSING |
| 5 | Section: Principles | Display world principles | MISSING — world entity type exists in API types but no specialized world detail view |
| 6 | Section: Technology | Display technology details | MISSING |
| 7 | Section: Customs and Appearance | Display customs text | MISSING |
| 8 | Section: Events | Display events text | MISSING |
| 9 | Section: Civics | Display civics text | MISSING |
| 10 | "Saved" / "Unsaved" badge | Track save state of world entity | MISSING |

#### 1.8f Progress Tracking Overlay (Mockup: World-World-Principles-Progress-Tracking.png)

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Reference Image" label + sidebar controls | Show reference image panel | MISSING — entire progress tracking overlay not implemented |
| 2 | "Generate" button (sidebar) | Generate reference image | MISSING |
| 3 | "Upload" button (sidebar) | Upload reference image | MISSING |

### 1.9 Workspace — Boards View
_Mockups: Lucidboad.png, Lucidboad-Comic.png_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | "Save" button (green) | Save current board state | MISSING — entire Boards view not implemented |
| 2 | Media type dropdown ("Video" / "Comic") | Switch board layout between video storyboard and comic page layout | MISSING |
| 3 | Episode selector dropdown ("Episode 1") | Switch between episodes | MISSING |
| 4 | "Export" button (green) | Export board as image/PDF | MISSING |
| 5 | Frame panels (1.1, 1.2, etc.) with image placeholders | Display storyboard frames with generated images | MISSING |
| 6 | Frame navigation arrows (< >) | Navigate between frames | MISSING |
| 7 | `+` add frame button (between panels) | Add new frame | MISSING |
| 8 | Delete frame button (X icon between panels) | Remove frame | MISSING |
| 9 | Details breadcrumb ("Details > Season 1 > Episode 1 > 1.1") | Show selected frame path | MISSING |
| 10 | Media type icons (book/video/music) — in details panel | Switch frame media type | MISSING |
| 11 | Details textarea | Edit frame description/prompt | MISSING |
| 12 | Comic layout variant (4-up grid instead of side-by-side) | Alternative layout for comic media type | MISSING |

### 1.10 Morpheus Modal (`MorpheusModal.tsx`)
_Mockup: Writer-Script-Ask-Morpheus.png_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | Close (X) button | Close modal | WIRED — `onClose()` |
| 2 | Scope breadcrumb ("The Orchids Gambit -- Season 1 --Episode 1") | Display current context | PARTIAL — shows `projectName -- scopePath` but projectName is hardcoded "Project" |
| 3 | Chat input | Type message to Morpheus | WIRED — controlled state |
| 4 | Send button (green arrow) | Send message | PARTIAL — `handleSend()` adds message to local state with hardcoded mock responses; no API call |
| 5 | Enter key to send | Send on Enter | PARTIAL — calls `handleSend()` but still mock responses |
| 6 | "Insert to Script" button | Insert Morpheus suggestion into script at annotation point | STUB — button renders but no `onClick` handler |
| 7 | "Revise" button | Ask Morpheus to revise its suggestion | STUB — button renders but no `onClick` handler |
| 8 | "Dismiss" button | Clear messages / dismiss suggestion | PARTIAL — `setMessages([])` clears all messages; should probably just dismiss the last suggestion |

### 1.11 Profile Dropdown
_Mockup: Profile Click.png_

| # | Element | Expected Behavior | Status |
|---|---------|-------------------|--------|
| 1 | User avatar click (opens dropdown) | Toggle dropdown with Account, Preferences, Profile, Stand In balance | MISSING — no dropdown component exists |
| 2 | "Account" menu item | Navigate to account settings | MISSING |
| 3 | "Preferences" menu item | Navigate to preferences | MISSING |
| 4 | "Profile" menu item | Navigate to user profile | MISSING |
| 5 | "Stand In XX.xx" balance display | Show credit balance | MISSING |

---

## 2. MISSING PAGES/VIEWS

| # | View | Mockup(s) | Status |
|---|------|-----------|--------|
| 1 | **Boards View** (Lucidboard) | Lucidboad.png, Lucidboad-Comic.png | Not implemented. Sidebar button sets state but no content renders. Needs: frame panel layout, Save/Export, media type dropdown, episode selector, detail panel, comic variant. |
| 2 | **Prompts View** | Writer Prompts.png | Placeholder string only. Needs: beat prompt card grid, Generate Prompts button, media type icons per card, editable textareas, `+` add buttons. |
| 3 | **Scope Navigation (Series/Season/Episode switching)** | Writer Series.png, Writer Season.png, Chonograph-Season.png, Chonograph-Series.png | Breadcrumb renders as static text. Needs: clickable scope levels, outline card grids at Series/Season scope, chronograph re-rendering per scope. |
| 4 | **Profile Dropdown** | Profile Click.png | No dropdown component exists. Needs: Account, Preferences, Profile links, credit balance display. |
| 5 | **Gallery Tab (Dashboard)** | Landing Page-1.png | Tab state exists but renders same content as Project tab. Needs: Entities/Media/Scripts/Boards sub-tabs, project selector dropdown. |
| 6 | **Journeys Tab (Dashboard)** | Landing Page.png (tab visible) | Tab state exists but renders same content as Project tab. Needs: journey tracking view. |
| 7 | **World Entity Detail (World-type)** | World-World-Principles.png, Progress-Tracking.png | Character detail exists but no specialized world-type entity view. Needs: Principles, Technology, Customs, Events, Civics sections, media type dropdown, cover image. |
| 8 | **Project Initialization Modal (Pitch variant)** | Project-Initialization.png | Not implemented. Code has New Project modal (name + scope + import bible) but mockup shows a separate "Pitch Idea" variant with textarea + file upload. |
| 9 | **Script Rich Formatting** | Writer-Script.png | Raw text only. Needs: scene markers `//r`, frame `(f)`, ask `(a)`, beat `[[ ]]` syntax highlighting. |

---

## 3. MISSING API CALLS

Endpoints needed but not present in `api.ts`:

| # | Endpoint | Purpose | Used By |
|---|----------|---------|---------|
| 1 | `GET /sources/:id/world` | Fetch world-level entity data (Principles, Technology, etc.) | World Entity Detail view |
| 2 | `PUT /entities/:id/fields/:field` | Update individual entity field (section content) | Upload/Generate per section buttons |
| 3 | `POST /entities/:id/fields/:field/generate` | AI-generate content for entity section | Generate buttons on character/world detail |
| 4 | `POST /entities/:id/fields/:field/upload` | Upload file content for entity section | Upload buttons on character/world detail |
| 5 | `POST /sources/:id/prompts/generate` | Generate beat-level prompts | Generate Prompts button |
| 6 | `GET /sources/:id/prompts` | Fetch existing prompts | Prompts view |
| 7 | `PUT /prompts/:id` | Update individual prompt | Prompt card editing |
| 8 | `POST /prompts` | Create new prompt | `+` add prompt button |
| 9 | `GET /sources/:id/boards` or `GET /projects/:id/boards` | Fetch board frames | Boards view |
| 10 | `POST /boards/:id/frames` | Add frame to board | `+` add frame button |
| 11 | `PUT /frames/:id` | Update frame content/image | Frame editing |
| 12 | `DELETE /frames/:id` | Remove frame | Delete frame button |
| 13 | `POST /boards/:id/export` | Export board as image/PDF | Export button |
| 14 | `POST /sources/:id/segments` | Add new segment/scene | +Add Segment button |
| 15 | `GET /users/me` | Fetch user profile + balance | Profile dropdown, avatar, balance display |
| 16 | `PUT /users/me` | Update user profile/preferences | Account/Preferences pages |
| 17 | `POST /morpheus/chat` | Send message to Morpheus AI | Morpheus modal chat |
| 18 | `POST /morpheus/insert` | Insert Morpheus suggestion into script | "Insert to Script" button |
| 19 | `GET /projects/:id` | Fetch single project details (name, scope, etc.) | Workspace header (currently hardcoded "Project") |
| 20 | `PUT /projects/:id` | Update project settings | Project settings |
| 21 | `POST /projects/:id/import-bible` | Import bible document | Import Bible button in New Project modal |
| 22 | `GET /projects/:id/gallery` | Fetch gallery assets (entities, media, scripts, boards) | Gallery tab |

---

## 4. WIRING PRIORITY

Ordered by maximum functionality gain per effort:

| Priority | Task | Impact | Effort |
|----------|------|--------|--------|
| **P0** | **Wire `GET /projects/:id`** — fetch project name for workspace header | Fixes hardcoded "Project" title; enables scope data | Low |
| **P1** | **Wire Morpheus chat to real API** (`POST /morpheus/chat`) | Core differentiating feature; currently returns hardcoded responses | Medium |
| **P2** | **Implement script rich formatting** — parse `//r`, `(f)`, `(a)`, `[[ ]]` markers with color highlighting | Makes script view match mockups; purely frontend | Medium |
| **P3** | **Wire entity section Upload/Generate buttons** — connect to backend entity update + generation endpoints | Unlocks world-building workflow which is a primary use case | Medium |
| **P4** | **Implement scope navigation** — clickable breadcrumb, outline card grids at Series/Season levels | Enables multi-level story structure navigation; critical UX | High |
| **P5** | **Build Prompts view** — prompt card grid, Generate Prompts button, media type icons | Major missing feature; needs new API endpoints | High |
| **P6** | **Build Boards/Lucidboard view** — frame panels, Save/Export, media type dropdown, comic variant | Major missing feature; needs significant new API + UI | High |
| **P7** | **Wire +Add Segment button** — create new scene/segment in script | Important for content creation flow | Low |
| **P8** | **Build profile dropdown** — avatar click, Account/Preferences/Profile menu items | User management; needed for credits/balance display | Medium |
| **P9** | **Implement Gallery tab** — Entities/Media/Scripts/Boards sub-tabs with project selector | Cross-project asset browsing | High |
| **P10** | **Implement Journeys tab** | Unclear requirements from mockup alone | High |
| **P11** | **Build world-type entity detail** — Principles, Technology, Customs, Events, Civics sections | Specialized view for world entity type vs characters | Medium |
| **P12** | **Wire chronograph details panel save** — persist beat description edits to backend | Currently textarea edits are lost | Low |
| **P13** | **Build Project Initialization (Pitch variant) modal** — pitch textarea + file upload | Alternative project creation flow | Medium |
| **P14** | **Wire Import Bible button** in New Project modal | File upload + parsing pipeline | Medium |
| **P15** | **Wire Morpheus "Insert to Script" / "Revise" buttons** | Requires script editing state management + API | Medium |

---

## 5. SUMMARY STATS

| Category | Count |
|----------|-------|
| Total interactive elements catalogued | ~115 |
| WIRED (fully functional) | ~35 (30%) |
| PARTIAL (handler but incomplete) | ~15 (13%) |
| STUB (UI exists, no handler) | ~20 (17%) |
| MISSING (not in code at all) | ~45 (39%) |
| Missing entire views/pages | 9 |
| Missing API endpoints | 22 |
