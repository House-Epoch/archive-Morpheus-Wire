# Lucid Lines Operations — Review & Issues Report

**Date:** March 10, 2026
**Scope:** Operations flowchart (Mermaid) + v1.1 UI screenshots

---

## What I'm Looking At

Your operations file is a massive Mermaid flowchart (~530 edges, ~170 nodes) that maps the entire Lucid Lines application: auth, project creation, world-building, script writing, the chronograph, boards, gallery, the context engine, and the AI pipeline (Morpheus + Input Judge). I cross-referenced every node and edge against the 20 UI screenshots in `Lucid Lines v1.1/`.

Below are the issues I found, grouped by severity and domain.

---

## 1. Diagram Structural Issues

### 1.1 Self-Referencing Auth Loop
**Line 247:** `claudecliauthorizationth ==> claudecliauthorizationth`
The Claude CLI auth node points to *itself*. This creates an infinite loop in the diagram. The intended behavior seems to be: attempt auth → if success → landing page, if fail → browser redirect → confirm → landing page. The self-loop should be removed; the success path already exists on line 294 (`claudecliauthorizationth ==> landingpage`).

### 1.2 Duplicated Save/Warning/Continue Subflows (×4)
The pattern `branchesNewGraphState → entityFieldChanging → newDirtyStoryGraph → potentialState → userSavesChanges → warningModal → continue → savesDirtyFields → displaySavedNotification` is copy-pasted **four times** (base + `_1`, `_2`, `_3`). Each instance represents a different trigger context (World Bible editing, Chronograph point editing, Script typing, Point rearranging), but the save pipeline itself is identical. This should be modeled as a **reusable subprocess/subgraph** in the Mermaid diagram to reduce complexity and make maintenance easier. As-is, any change to the save flow requires updating four parallel paths.

### 1.3 Missing "False" Branch on Initial List Check
Lines 415-420: `rawStoryGraph → initialListCheck → True → setPoints`. The check asks "True if first time populating graph" but there's **no False branch**. What happens on subsequent loads when the graph already has data? This is a critical gap — presumably the existing graph loads directly into the active state, but that path isn't documented.

### 1.4 No Error/Failure Paths
The entire ingestion pipeline (`uploadFiles → ingestToContextEngine → normalizeMaterials → lintSpellcheck → organizeAndRefine → worldBiblePopulate → activeStoryGraph → projectReady`) is a happy path only. There are no branches for:
- Material normalization failure (corrupt file, unsupported format)
- LLM inference failure or timeout (Claude Opus call for story architecture)
- Image-to-text translation failure (Replicate Isaac 0.1 on line 266)
- Lint/spellcheck finding critical issues that block ingestion

Each of these needs at minimum an error state that feeds back to the user.

### 1.5 Continuity Approval Dead End
`handleContinuityFlags → displaysContinuityReport → editsOrApprovesSuggestion` — after the user edits or approves the suggestion, the flow **stops**. There's no edge showing where approved fixes get applied (back to the dirty graph? directly to the active graph? trigger a re-save?). This is a critical gap in the continuity system's loop.

---

## 2. Naming & Terminology Issues

### 2.1 "Phycology" → Should Be "Psychology"
Used consistently throughout (lines 84, 435-444, 449, 611): `phycology` is the study of algae. The intended term is **psychology**. This flows into the World Graph entity model and will surface in your database schema, API, and UI labels if not corrected now.

### 2.2 Inconsistent Node Naming Conventions
The Mermaid node IDs mix several patterns:
- `editsentityfiels` (typo: "fiels" → "fields", also missing camelCase)
- `editpointdetailspoint` (redundant "point" at end)
- `claudecliauthorizationth` (truncated, hard to parse)
- `thesechangesmayeffectsea` (reads like a sentence fragment, truncated)
- `displaysavednotification` vs `displayscontinuityreport` (inconsistent verb form)

Recommendation: Adopt a consistent `verbNounContext` pattern for all node IDs (e.g., `editEntityFields`, `displaySaveConfirmation`, `authorizeClaude`).

### 2.3 Typos in Labels
- `editsentityfiels` → "Edits Entity Fields"
- `Repsonse` → "Response" (line 157)
- `Cynlinder= DB` → "Cylinder = DB" (line 56)
- `reate as you go` → "create as you go" in "What is a journey" (line 218)
- `Fileds chains` → "Fields chains" (line 188)
- `Tendenacies` → "Tendencies" (line 141)
- `stroy card` → "story card" (line 170)

---

## 3. Flow Logic Issues

### 3.1 Two Morpheus Paths with Different Backends
There are two distinct "Ask Morpheus" flows:

**Path A — Script Point View (inline):**
`scriptPointView → askMorpheus → claudeReviews → pointScopeAndCurrentRelated → response`

**Path B — Chronograph Chatbox:**
`defaultLandingChronograph → askMorpheusChatBox → instanceInputJudgeAction`
Also: `askMorpheusChatBox → setPointChainRequest → submitUserInput → instanceInputJudgeAction`

Path A goes directly to Claude for review. Path B goes through the Input Judge Action (the orange context engine nodes). This means the same "Ask Morpheus" feature behaves differently depending on whether you're in Script View vs. Chronograph View. Is this intentional? If so, the diagram should annotate *why* — the user might expect consistent AI behavior across views.

### 3.2 Input Judge Action — Underspecified Core
The `inputJudgeAction` node (orange-highlighted) is the central AI routing mechanism. It connects to:
- Entity scaffold context selection
- Event point chain scoping
- Cache
- Response

But the decision logic inside `inputJudgeAction` is a black box in this diagram. What determines whether it queries entity context vs. event chains vs. cache? This is the most critical architectural component and it needs explicit branching logic documented, not just "Input Judge Action" as a single node.

### 3.3 Point Hierarchy Complexity
The point system branches into three hierarchy levels:
- **Top:** `scene_1 → setTopHierarchy`, `panel_2 → setTopHierarchy`
- **Mid:** `scene_2 → setMidHierarchy`, `panel_1 → setMidHierarchy`
- **Low:** `scene_3 → lowPointHierarchy`, `panel_3 → lowPointHierarchy`

But `scene_1`, `scene_2`, `scene_3` come from different parent chains (episodes from season_1, episodes from season, episode directly). The mapping of which scene feeds which hierarchy tier seems to depend on the *path* through the graph rather than any explicit property. This will be extremely hard to implement correctly without a clear rule like "hierarchy tier is determined by X property on the point."

### 3.4 Prompt Generation — Dual Feed Problem
Visual, Dialogue, Action nodes feed prompts in two ways:
1. **Direct:** `visual → imagesprompt`, `dialogue → dialogueprompt` (lines 507-513)
2. **Via Agent Pipeline:** `lowestPointSwimlane → agentImagePrompt → inputJudgeAction → processRequestInParallel → setPrompts → imagesprompt` (lines 504-518)

Both paths write to the same prompt nodes. Which takes priority? Are they for different use cases (manual vs. auto-generated)? The diagram doesn't clarify the relationship.

---

## 4. UI ↔ Flowchart Gaps

### 4.1 New Project Modal Sequence Unclear
The flowchart shows: `selectsNewProject → newProjectSetupModal → setupProjectNameAndCreate → ideaModal → uploadFiles`

But the screenshots show **two different modals**:
- **Modal 1 (New Project.png):** "Project Name" field + "Scope" dropdown (Series) + "Import Bible" button
- **Modal 2 (Project-Initialization.png):** "Pitch Idea" text area + Upload button + file list

The flowchart doesn't show Modal 1 separately — it jumps from `newProjectSetupModal` to `setupProjectNameAndCreate` to `ideaModal`. The flow should explicitly show: New Project Modal (name + scope) → Idea Modal (pitch + upload) as two distinct steps.

### 4.2 Comic Board Numbering Gap
The Lucidboard-Comic screenshot shows panels numbered 1.1, 1.3, 1.4, 1.5 — **panel 1.2 is missing**. If this represents a deleted panel, the UI should either renumber or show a visual gap indicator. The flowchart has no concept of panel deletion/reordering in board view.

### 4.3 Chronograph Scope Transitions Not in Flow
The screenshots show three distinct Chronograph zoom levels:
- **Series level** (Chonograph-Series.png): X-axis = Seasons 1-5
- **Season level** (Chonograph-Season.png): X-axis = Episodes 1-10
- **Episode level** (Chonograph-Script.png): X-axis = Beats 1-10

The flowchart only has `defaultLandingChronograph` as a single node labeled "Chronograph Highest Point Scope." The drilling down between scope levels (Series → Season → Episode) isn't modeled. How does the user navigate between these? Click on a data point? Breadcrumb? The `Series > Season > Episode` breadcrumb is visible in the Script views but not wired in the flow.

### 4.4 "Journeys" Tab — Coming Soon but Always Visible
The flowchart correctly shows `selectsJournies → comingSoon`, but every UI screenshot shows "Journeys" as an active, clickable nav tab alongside "Project" and "Gallery." Should it render as disabled/greyed out, or show an inline "Coming Soon" state rather than navigating to a dead end?

### 4.5 Writer Prompts View Not in Flow
The "Writer Prompts" screenshot shows a grid of prompt cards (Season > Episode > Beat) with a "Generate Prompts" button. This entire view — navigating to it, generating prompts, editing prompt cards — has no representation in the flowchart. The `setPrompts` node exists in the backend but there's no frontend path for the user to reach or interact with the Prompts tab.

### 4.6 Entities Sidebar in Writer View
The Writer Script screenshot shows an "Entities" sidebar on the right with character avatars and tags. The flowchart doesn't model entity sidebar interactions from within the Writer view — only from the World Bible landing page. Can users click an entity in the Writer sidebar? Does it navigate to World? Open a mini-profile? This interaction path is missing.

### 4.7 Board Image Area
The Chronograph views (Season and Episode level) show a "Board Image" area in the bottom-right that's empty in the screenshots. The flowchart mentions `pointBoards` and prompt outputs but doesn't show how generated images flow back into the Board Image display area.

---

## 5. Architecture Concerns

### 5.1 Dirty Graph State Management
The "branches new graph state unsaved" concept is powerful but raises questions:
- What happens if the user has dirty changes in World Bible, navigates to Writer, makes script changes, then saves? Are there two dirty branches? Do they merge?
- The diagram shows entity field changes creating dirty World Graph AND dirty Story Graph. If both are dirty simultaneously, what's the save order? Can they conflict?

### 5.2 Claude Haiku for Fix Suggestions — Model Clarity
Lines 212-214 reference "Claude Haiku" specifically for staging potential fix suggestions for continuity conflicts. But the ingestion pipeline references "Claude Opus 4.6" for story architecture inference (line 12). The model selection strategy (when Haiku vs. Opus vs. Sonnet) should be documented as a decision table, not embedded in individual node labels.

### 5.3 Socket Scheduling for Lowest Points
`pointBoards → schedulePointsToSockets → lowestPointSwimlane → agentImagePrompt` implies WebSocket-based real-time processing for the lowest-grain story points. But the diagram doesn't show: what triggers the schedule? Is it on-save? On-navigate? Background job? How are socket connections managed per-project?

---

## 6. Recommended Refinements

1. **Extract save subprocess** — Create a named subgraph for the save/warning/continuity pipeline and reference it from all four trigger contexts
2. **Add error branches** — At minimum: ingestion failure, LLM timeout, auth failure recovery
3. **Close the continuity loop** — Show where approved fixes get applied after `editsOrApprovesSuggestion`
4. **Fix the False branch** — Document what happens on non-initial graph loads
5. **Annotate the Input Judge** — Break it into explicit decision branches with conditions
6. **Fix all typos** — Especially "phycology" → "psychology" before it hits the data model
7. **Add Chronograph scope transitions** — Model the drill-down between Series/Season/Episode views
8. **Add Prompts tab flow** — Wire up the frontend path to the Writer Prompts view
9. **Remove self-loop** — Delete `claudecliauthorizationth ==> claudecliauthorizationth`
10. **Document model selection** — Create a table: task → model (Haiku/Sonnet/Opus) → reasoning
