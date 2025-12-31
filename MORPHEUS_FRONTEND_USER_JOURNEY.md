# Morpheus Script v2 — Frontend Rundown & User Journey

## Document Purpose

This document provides a **frontend-only** specification for Morpheus Script v2, covering:
- Complete user journey from landing to export
- UI components and their interactions
- State management patterns
- Visual design system
- Page-by-page breakdown

---

# 1. TECH STACK & SETUP

## 1.1 Frontend Technologies

| Technology | Version | Purpose |
|------------|---------|---------|
| Next.js | 15 | App router, server components |
| React | 19 | UI framework |
| TypeScript | 5 | Type safety |
| Zustand | 5 | State management |
| Radix UI | Latest | Accessible primitives |
| Tailwind CSS | 4 | Styling |
| D3.js | 7 | Chronograph visualizations |
| Recharts | 2 | Analytics charts |
| Framer Motion | 11 | Animations |

## 1.2 Project Structure

```
frontend/
├── src/
│   ├── app/                      # Next.js App Router
│   │   ├── page.tsx              # Landing page
│   │   ├── layout.tsx            # Root layout
│   │   ├── globals.css
│   │   │
│   │   ├── (auth)/               # Auth group
│   │   │   ├── login/
│   │   │   └── signup/
│   │   │
│   │   ├── dashboard/            # Main dashboard
│   │   │   └── page.tsx
│   │   │
│   │   ├── stories/
│   │   │   ├── page.tsx          # Stories list
│   │   │   ├── new/
│   │   │   │   └── page.tsx      # New story wizard
│   │   │   └── [id]/
│   │   │       ├── page.tsx      # Story overview
│   │   │       ├── outline/
│   │   │       │   └── page.tsx  # Outline editor
│   │   │       ├── scenes/
│   │   │       │   └── page.tsx  # Scene management
│   │   │       ├── chronograph/
│   │   │       │   └── page.tsx  # Visual editor
│   │   │       └── export/
│   │   │           └── page.tsx  # Export options
│   │   │
│   │   └── pitches/
│   │       └── page.tsx          # Saved pitches
│   │
│   ├── components/
│   │   ├── ui/                   # Base UI components
│   │   ├── layout/               # Layout components
│   │   ├── story/                # Story-specific
│   │   ├── chronograph/          # Chronograph components
│   │   ├── tags/                 # Tag components
│   │   └── shared/               # Shared components
│   │
│   ├── lib/
│   │   ├── api.ts                # API client
│   │   ├── supabase.ts           # Supabase client
│   │   ├── utils.ts              # Utilities
│   │   ├── tags.ts               # Tag utilities
│   │   └── colors.ts             # Color calculations
│   │
│   ├── store/
│   │   ├── storyStore.ts
│   │   ├── outlineStore.ts
│   │   ├── sceneStore.ts
│   │   ├── chronographStore.ts
│   │   └── uiStore.ts
│   │
│   ├── hooks/
│   │   ├── useStory.ts
│   │   ├── useOutline.ts
│   │   ├── useChronograph.ts
│   │   └── useEntityProfile.ts
│   │
│   └── types/
│       ├── story.ts
│       ├── scene.ts
│       ├── entity.ts
│       └── chronograph.ts
│
├── public/
│   └── assets/
│
└── package.json
```

---

# 2. USER JOURNEY OVERVIEW

## 2.1 Journey Map

```
┌─────────────────────────────────────────────────────────────────────┐
│                     MORPHEUS SCRIPT USER JOURNEY                    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐     │
│  │  LANDING │───▶│  SIGNUP  │───▶│DASHBOARD │───▶│NEW STORY │     │
│  │   PAGE   │    │  /LOGIN  │    │          │    │  WIZARD  │     │
│  └──────────┘    └──────────┘    └────┬─────┘    └────┬─────┘     │
│                                       │               │            │
│                                       ▼               ▼            │
│                                  ┌──────────┐   ┌──────────┐       │
│                                  │  SAVED   │   │  OUTLINE │       │
│                                  │ PITCHES  │   │  EDITOR  │       │
│                                  └──────────┘   └────┬─────┘       │
│                                                      │             │
│         ┌────────────────────────────────────────────┤             │
│         │                                            │             │
│         ▼                                            ▼             │
│    ┌──────────┐                                ┌──────────┐        │
│    │  SCENE   │◀───────────────────────────────│CHRONOGRAPH│       │
│    │ MANAGER  │                                │  EDITOR  │        │
│    └────┬─────┘                                └──────────┘        │
│         │                                                          │
│         ▼                                                          │
│    ┌──────────┐    ┌──────────┐                                   │
│    │  STORY   │───▶│  EXPORT  │                                   │
│    │ OVERVIEW │    │          │                                   │
│    └──────────┘    └──────────┘                                   │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

## 2.2 Journey Phases

| Phase | Pages | User Goal |
|-------|-------|-----------|
| **Discovery** | Landing | Understand product value |
| **Onboarding** | Signup/Login | Create account |
| **Home Base** | Dashboard | See all projects, quick actions |
| **Creation** | New Story Wizard | Set up new narrative |
| **Structure** | Outline Editor | Build story structure |
| **Visualization** | Chronograph | Visual story manipulation |
| **Writing** | Scene Manager | Write and refine scenes |
| **Review** | Story Overview | See full picture |
| **Delivery** | Export | Get final output |

---

# 3. PAGE-BY-PAGE BREAKDOWN

## 3.1 Landing Page (`/`)

### Purpose
Convert visitors into users by demonstrating value.

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  NAVBAR                                          [Login] [Start]│
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│                    MORPHEUS SCRIPT                              │
│           Context-Aware Narrative Orchestration                 │
│                                                                 │
│              [Start Writing] [See Demo]                         │
│                                                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐    │
│   │ Feature │    │ Feature │    │ Feature │    │ Feature │    │
│   │    1    │    │    2    │    │    3    │    │    4    │    │
│   │Adaptive │    │Emotional│    │ Visual  │    │ Entity  │    │
│   │ Length  │    │Tracking │    │  Edit   │    │  Arcs   │    │
│   └─────────┘    └─────────┘    └─────────┘    └─────────┘    │
│                                                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   [Interactive Demo: Chronograph Preview]                       │
│                                                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   Pricing / CTA / Footer                                        │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Key Interactions
- **CTA Buttons**: Route to signup
- **Demo Preview**: Interactive Chronograph sample
- **Feature Cards**: Expandable with details

---

## 3.2 Dashboard (`/dashboard`)

### Purpose
Central hub for all user projects and quick actions.

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  SIDEBAR          │  DASHBOARD                                  │
│  ─────────        │  ─────────                                  │
│                   │                                             │
│  📊 Dashboard     │  Welcome back, [User]                       │
│  📖 Stories       │                                             │
│  💡 Pitches       │  ┌─ QUICK ACTIONS ───────────────────────┐  │
│  ⚙️  Settings     │  │                                       │  │
│                   │  │  [+ New Story]  [📋 From Pitch]       │  │
│                   │  │                                       │  │
│                   │  └───────────────────────────────────────┘  │
│                   │                                             │
│                   │  ┌─ RECENT STORIES ──────────────────────┐  │
│                   │  │                                       │  │
│                   │  │  ┌────────┐ ┌────────┐ ┌────────┐    │  │
│                   │  │  │Story 1 │ │Story 2 │ │Story 3 │    │  │
│                   │  │  │████░░░░│ │██████░░│ │████████│    │  │
│                   │  │  │ 45%    │ │ 78%    │ │ Done   │    │  │
│                   │  │  └────────┘ └────────┘ └────────┘    │  │
│                   │  │                                       │  │
│                   │  └───────────────────────────────────────┘  │
│                   │                                             │
│                   │  ┌─ USAGE THIS MONTH ────────────────────┐  │
│                   │  │  Stories: 3/10  │  Cost: $2.45        │  │
│                   │  └───────────────────────────────────────┘  │
│                   │                                             │
└───────────────────┴─────────────────────────────────────────────┘
```

### Components

```typescript
// StoryCard.tsx
interface StoryCardProps {
  id: string;
  title: string;
  genre: string;
  lengthTier: string;
  status: 'draft' | 'outlining' | 'writing' | 'completed';
  progress: number;
  updatedAt: Date;
  entitySymbols: string[];  // ["◆", "■", "▲"]
}

// QuickActionButton.tsx
interface QuickActionProps {
  icon: ReactNode;
  label: string;
  onClick: () => void;
  variant: 'primary' | 'secondary';
}
```

### User Actions
- **New Story**: Opens wizard
- **From Pitch**: Opens pitch selector modal
- **Story Card Click**: Opens story overview
- **Story Card Menu**: Edit, Archive, Delete

---

## 3.3 New Story Wizard (`/stories/new`)

### Purpose
Guide user through story setup with clear steps.

### Layout — Multi-Step Wizard

```
┌─────────────────────────────────────────────────────────────────┐
│  NEW STORY                                              [Close] │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ PROGRESS ─────────────────────────────────────────────────┐ │
│  │  ● Basics  ○ Length  ○ Cast  ○ Review                      │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ╔═══════════════════════════════════════════════════════════╗ │
│  ║  STEP 1: BASICS                                           ║ │
│  ║                                                           ║ │
│  ║  Title                                                    ║ │
│  ║  ┌─────────────────────────────────────────────────────┐  ║ │
│  ║  │ The Jade Conspiracy                                 │  ║ │
│  ║  └─────────────────────────────────────────────────────┘  ║ │
│  ║                                                           ║ │
│  ║  Pitch / Premise                                          ║ │
│  ║  ┌─────────────────────────────────────────────────────┐  ║ │
│  ║  │ A courtesan in the imperial palace discovers a     │  ║ │
│  ║  │ conspiracy that threatens the throne...            │  ║ │
│  ║  │                                                     │  ║ │
│  ║  └─────────────────────────────────────────────────────┘  ║ │
│  ║                                                           ║ │
│  ║  Genre                                                    ║ │
│  ║  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐        ║ │
│  ║  │ Thriller│ │ Romance │ │ Drama   │ │ Fantasy │        ║ │
│  ║  │    ●    │ │         │ │         │ │         │        ║ │
│  ║  └─────────┘ └─────────┘ └─────────┘ └─────────┘        ║ │
│  ║                                                           ║ │
│  ╚═══════════════════════════════════════════════════════════╝ │
│                                                                 │
│  [Save as Pitch]                              [Back] [Continue] │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Step 2: Length Tier Selection

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 2: LENGTH TIER                                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  How long should your story be?                                │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ ○ SHORT FORM          < 3 min     500-1,500 words          │
│  │   TikTok, social media, micro-content                      │
│  ├─────────────────────────────────────────────────────────────┤
│  │ ○ SHORT STORY         3-10 min    1,500-5,000 words        │
│  │   Blog posts, flash fiction, vignettes                     │
│  ├─────────────────────────────────────────────────────────────┤
│  │ ● MEDIUM PRODUCTION   12-15 min   5,000-8,000 words        │
│  │   YouTube episodes, podcast scripts                        │
│  │   ✓ Character arcs  ✓ 1 subplot  ✓ Relationship tracking  │
│  ├─────────────────────────────────────────────────────────────┤
│  │ ○ FULL PRODUCTION     30-45 min   15,000-25,000 words      │
│  │   TV pilot, long-form content                              │
│  │   ✓ Full arcs  ✓ 2 subplots  ✓ Chronograph enabled        │
│  ├─────────────────────────────────────────────────────────────┤
│  │ ○ FEATURE LENGTH      90-210 min  60,000-120,000 words     │
│  │   Full screenplay, novel                                   │
│  │   ✓ Everything  ✓ 500-point emotional library              │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  Estimated cost: $1.50 - $2.50                                 │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Step 3: Cast Selection (Optional)

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 3: CAST                                                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ IMPORT FROM WORLD BIBLE ──────────────────────────────────┐ │
│  │ [Select World Bible ▼]                    [Import Entities] │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  — OR CREATE NEW —                                             │
│                                                                 │
│  ┌─ CHARACTERS ───────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ┌──────────────────────────────────────────────────────┐  │ │
│  │  │ ◆ [CHAR_MEI]              Protagonist    [Edit] [X]  │  │ │
│  │  │   Mei • Courtesan with hidden agenda                 │  │ │
│  │  │   Arc: Transformation                                │  │ │
│  │  └──────────────────────────────────────────────────────┘  │ │
│  │                                                             │ │
│  │  ┌──────────────────────────────────────────────────────┐  │ │
│  │  │ ■ [CHAR_EMPEROR]          Antagonist     [Edit] [X]  │  │ │
│  │  │   The Emperor • Mysterious ruler                     │  │ │
│  │  │   Arc: Fall                                          │  │ │
│  │  └──────────────────────────────────────────────────────┘  │ │
│  │                                                             │ │
│  │  [+ Add Character]                                         │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ LOCATIONS ────────────────────────────────────────────────┐ │
│  │  ⬡ [LOC_JADE_PAVILION]                         [Edit] [X] │ │
│  │  ⬢ [LOC_THRONE_ROOM]                           [Edit] [X] │ │
│  │  [+ Add Location]                                          │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Step 4: Review & Create

```
┌─────────────────────────────────────────────────────────────────┐
│  STEP 4: REVIEW                                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ STORY SUMMARY ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  Title:        The Jade Conspiracy                         │ │
│  │  Genre:        Thriller                                    │ │
│  │  Length:       Medium Production (5,000-8,000 words)       │ │
│  │                                                             │ │
│  │  Structure:    3 acts, 12 scenes                           │ │
│  │  Characters:   3 (◆ Mei, ■ Emperor, ▲ Lin)                │ │
│  │  Locations:    2                                           │ │
│  │                                                             │ │
│  │  Est. Cost:    $1.80                                       │ │
│  │  Est. Time:    15-20 minutes                               │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ CAST PREVIEW ─────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │   ◆ MEI              ■ EMPEROR          ▲ LIN             │ │
│  │   Transformation     Fall               Test              │ │
│  │                                                             │ │
│  │   Relationships to track:                                  │ │
│  │   ◆⇄■ Mei-Emperor (allies_to_lovers)                      │ │
│  │   ◆⇄▲ Mei-Lin (friends_to_enemies)                        │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│                                      [Back] [Create Story →]   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Component: Add Character Modal

```
┌─────────────────────────────────────────────────────────────────┐
│  ADD CHARACTER                                           [X]    │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Name                                                          │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ Mei                                                         │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  Canonical Tag (auto-generated)                                │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ [CHAR_MEI]                                            ✓    │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  Role                                                          │
│  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐              │
│  │  Protag │ │ Antag   │ │  Ally   │ │ Other   │              │
│  │    ●    │ │         │ │         │ │         │              │
│  └─────────┘ └─────────┘ └─────────┘ └─────────┘              │
│                                                                 │
│  Arc Type                                                      │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ Transformation                                          ▼  │
│  └─────────────────────────────────────────────────────────────┘
│  "Character starts flawed, transforms through struggle"        │
│                                                                 │
│  Brief Description                                             │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ A courtesan who weaponizes beauty while hiding her         │
│  │ true identity and agenda...                                │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  Symbol: ◆  Color: ████ #4A90D9                               │
│                                                                 │
│                                            [Cancel] [Add →]    │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3.4 Outline Editor (`/stories/[id]/outline`)

### Purpose
Build story structure with 3 options per act.

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  THE JADE CONSPIRACY — OUTLINE                        [Actions] │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ ACT TABS ─────────────────────────────────────────────────┐ │
│  │  [Act 1: Setup ✓] [Act 2: Confrontation ◐] [Act 3 ○]      │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ OPTIONS ──────────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐        │ │
│  │  │  OPTION A   │  │  OPTION B   │  │  OPTION C   │        │ │
│  │  │  ─────────  │  │  ─────────  │  │  ─────────  │        │ │
│  │  │  Expected   │  │  Character  │  │  Unexpected │        │ │
│  │  │   Path      │  │   Focus     │  │   Angle     │        │ │
│  │  │             │  │             │  │             │        │ │
│  │  │ Scene 1:    │  │ Scene 1:    │  │ Scene 1:    │        │ │
│  │  │ Mei arrives │  │ Mei's past  │  │ We start    │        │ │
│  │  │ at palace   │  │ haunts her  │  │ with Emperor│        │ │
│  │  │             │  │             │  │             │        │ │
│  │  │ Scene 2:    │  │ Scene 2:    │  │ Scene 2:    │        │ │
│  │  │ Meeting the │  │ First test  │  │ Mei watches │        │ │
│  │  │ Emperor     │  │ of loyalty  │  │ from shadows│        │ │
│  │  │             │  │             │  │             │        │ │
│  │  │  [Select]   │  │  [Select]   │  │  [Select]   │        │ │
│  │  └─────────────┘  └─────────────┘  └─────────────┘        │ │
│  │                                                             │ │
│  │  [⟳ Respin All]                   Cost: $0.09 per spin    │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ OPERATOR MODE ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  Guide the AI:                                             │ │
│  │  ┌─────────────────────────────────────────────────────┐   │ │
│  │  │ @idea Focus on the political intrigue. I want the  │   │ │
│  │  │ Emperor to seem trustworthy at first...            │   │ │
│  │  └─────────────────────────────────────────────────────┘   │ │
│  │                                                             │ │
│  │  Context Mode:                                             │ │
│  │  ○ Add Context  ○ Restrict Context  ● Neutral             │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│                                            [← Back] [Approve →] │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### After Selection — Scene Cards View

```
┌─────────────────────────────────────────────────────────────────┐
│  ACT 1: SETUP — SELECTED                                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ SCENE CARDS ──────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ┌────────────────┐  ┌────────────────┐                    │ │
│  │  │ SCENE 1.1      │  │ SCENE 1.2      │                    │ │
│  │  │ ══════════════ │  │ ══════════════ │                    │ │
│  │  │                │  │                │                    │ │
│  │  │ ⬡ Jade Pavilion│  │ ⬢ Throne Room │                    │ │
│  │  │ 🌅 Evening     │  │ 🌙 Night       │                    │ │
│  │  │                │  │                │                    │ │
│  │  │ Characters:    │  │ Characters:    │                    │ │
│  │  │ ◆ ■            │  │ ◆ ■ ▲         │                    │ │
│  │  │                │  │                │                    │ │
│  │  │ Beats:         │  │ Beats:         │                    │ │
│  │  │ • Mei arrives  │  │ • Formal intro │                    │ │
│  │  │ • First glimpse│  │ • Lin's warning│                    │ │
│  │  │ • Sets goal    │  │ • First test   │                    │ │
│  │  │                │  │                │                    │ │
│  │  │ ████████       │  │                │                    │ │
│  │  │ Tension: 0.6   │  │ Tension: 0.4   │                    │ │
│  │  │                │  │                │                    │ │
│  │  │ [Edit] [Write] │  │ [Edit] [Write] │                    │ │
│  │  └────────────────┘  └────────────────┘                    │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ CONFLICT FLAGS ───────────────────────────────────────────┐ │
│  │  ⚠️ [CHAR_LIN] appears in 1.2 but has no introduction     │ │
│  │     [Auto-fix] [Dismiss]                                   │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3.5 Chronograph (`/stories/[id]/chronograph`)

### Purpose
Visual story manipulation through entity lanes and outline cards.

### Layout — Timeline View

```
┌─────────────────────────────────────────────────────────────────┐
│  CHRONOGRAPH — THE JADE CONSPIRACY              [View ▼] [Export]│
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ VIEW CONTROLS ────────────────────────────────────────────┐ │
│  │  [Timeline ●] [Entity Focus] [Graph]    Zoom: [−][100%][+] │ │
│  │  [ ] Show Projections  [ ] Show Relationships              │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ ENTITY LANES ─────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ◆ MEI      ●━━━●━━━━●━━●━━━━━━●━━━━●━━━━●━━●━━━━●        │ │
│  │             Hopeful → Conflicted → Determined → Resolved   │ │
│  │                                                             │ │
│  │  ■ EMPEROR  ●━━━━━●━━━━━━●━━━●━━━━━━━●━━━━━━●━━━━●        │ │
│  │             Commanding → Vulnerable → Exposed              │ │
│  │                                                             │ │
│  │  ▲ LIN      ●━━━━━━━●━━━━━━━●━━━━━●━━━━━━━━●━━━━━━●       │ │
│  │             Loyal → Suspicious → Betrayed                  │ │
│  │                                                             │ │
│  │  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─  │ │
│  │                                                             │ │
│  │  ◆⇄■        ◇━━◇━━━◇━━━━◇━━◇━━━━━◇━━━━◇━━━━━◇            │ │
│  │  MEI-EMP    Distant → Intrigued → Trust → Love            │ │
│  │                                                             │ │
│  │  ◆⇄▲        ◈━━━━◈━━━━━━◈━━━━━◈━━━━━━━◈━━━━◈              │ │
│  │  MEI-LIN    Friends → Strained → Broken                   │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ OUTLINE CARDS ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │    ACT 1              │     ACT 2           │    ACT 3     │ │
│  │  ┌─────┐ ┌─────┐      │  ┌─────┐ ┌─────┐   │  ┌─────┐     │ │
│  │  │ 1.1 │ │ 1.2 │      │  │ 2.1 │ │ 2.2 │   │  │ 3.1 │     │ │
│  │  │█████│ │█████│      │  │▓▓▓▓▓│ │▓▓▓▓▓│   │  │░░░░░│     │ │
│  │  │ ◆■  │ │◆■▲  │      │  │ ◆■  │ │ ◆▲  │   │  │◆■▲  │     │ │
│  │  └──┬──┘ └──┬──┘      │  └──┬──┘ └──┬──┘   │  └──┬──┘     │ │
│  │     │       │         │     │       │      │     │        │ │
│  │  ───┴───────┴─────────┼─────┴───────┴──────┼─────┴──────  │ │
│  │                       │                    │               │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ COLOR LEGEND ─────────────────────────────────────────────┐ │
│  │  Valence: ████ Neg        ████ Neutral     ████ Positive  │ │
│  │  Stakes:  ░░░ Low         ▓▓▓ Medium       ███ High       │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Layout — Entity Focus View

```
┌─────────────────────────────────────────────────────────────────┐
│  CHRONOGRAPH — ENTITY FOCUS: ◆ MEI                   [← Back]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ ARC VISUALIZATION ────────────────────────────────────────┐ │
│  │                                                             │ │
│  │   HIGH AROUSAL                                              │ │
│  │        ↑        ╭───●───╮                                   │ │
│  │        │       ╱    ↑   ╲   ← CLIMAX (Scene 2.3)           │ │
│  │        │      ╱  CRISIS  ╲                                  │ │
│  │        │     ●            ●                                 │ │
│  │        │    ╱              ╲                                │ │
│  │   NEG ─┼───●────────────────●─── POS                       │ │
│  │        │  ↑                  ╲                              │ │
│  │        │ START               ●                              │ │
│  │        │                      ↓ END                         │ │
│  │        ↓                                                    │ │
│  │   LOW AROUSAL                                               │ │
│  │                                                             │ │
│  │   Arc: TRANSFORMATION        Progress: ████████░░ 78%       │ │
│  │   Deviation from template: 12% (within bounds)             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ EVENT TIMELINE ───────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ●━━━━━━━●━━━━━━━━●━━━━━━●━━━━━━━━●━━━━━━●━━━━●           │ │
│  │  │       │        │      │        │      │     │           │ │
│  │  SETUP  RISING  RISING  CRISIS  CLIMAX  RES   RES          │ │
│  │                                                             │ │
│  │ ┌────────────────────────────────────────────────────────┐ │ │
│  │ │ Scene 1.1: "Mei's Arrival"                            │ │ │
│  │ │ Emotional: Hopeful with underlying anxiety            │ │ │
│  │ │ Event: Mei enters the palace, hiding her true purpose │ │ │
│  │ │ ████████ V:+0.2 A:0.5 S:0.3                          │ │ │
│  │ └────────────────────────────────────────────────────────┘ │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ RELATIONSHIPS ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ◆⇄■ MEI-EMPEROR           ◆⇄▲ MEI-LIN                    │ │
│  │  Type: Allies to Lovers     Type: Friends to Enemies       │ │
│  │  State: Growing Trust       State: Hidden Tension          │ │
│  │  Tension: ██████░░░░        Tension: ████████░░            │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Component — Card Editor Modal

```
┌─────────────────────────────────────────────────────────────────┐
│  EDIT OUTLINE CARD — Scene 2.1                           [X]   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Title                                                         │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ The Emperor's Confession                                    │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  ┌─ ENTITY EVENTS ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ◆ MEI                                    [Edit] [Remove]  │ │
│  │  ┌───────────────────────────────────────────────────────┐ │ │
│  │  │ Headline: Mei's walls begin to crumble                │ │ │
│  │  │ Emotion: ████████ Vulnerable (V:+0.1, A:0.6)          │ │ │
│  │  │ Arc Beat: Crisis                                      │ │ │
│  │  └───────────────────────────────────────────────────────┘ │ │
│  │                                                             │ │
│  │  ■ EMPEROR                                [Edit] [Remove]  │ │
│  │  ┌───────────────────────────────────────────────────────┐ │ │
│  │  │ Headline: The mask slips                              │ │ │
│  │  │ Emotion: ████████ Exposed (V:-0.2, A:0.7)             │ │ │
│  │  │ Arc Beat: Crisis                                      │ │ │
│  │  └───────────────────────────────────────────────────────┘ │ │
│  │                                                             │ │
│  │  [+ Add Entity to Scene]                                   │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ EMOTIONAL ADJUSTMENT ─────────────────────────────────────┐ │
│  │                                                             │ │
│  │          HIGH AROUSAL                                       │ │
│  │               ↑                                             │ │
│  │               │     ●  ← Current                           │ │
│  │               │    ╱                                       │ │
│  │    NEGATIVE ──┼───○───────── POSITIVE                      │ │
│  │               │     ╲                                      │ │
│  │               │      ○  ← Click to set target              │ │
│  │               ↓                                             │ │
│  │          LOW AROUSAL                                        │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ INFERENCE PREVIEW ────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ⚠️ This change will affect:                               │ │
│  │     • Scene 2.2 — Mei's emotional trajectory               │ │
│  │     • Scene 2.3 — Relationship MEI⇄EMPEROR                 │ │
│  │     • Scene 3.1 — Arc climax timing                        │ │
│  │                                                             │ │
│  │  [Preview Changes]                                         │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  [Cancel]                              [This Scene Only] [Save] │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3.6 Scene Manager (`/stories/[id]/scenes`)

### Purpose
Write and refine individual scenes.

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  SCENE MANAGER — THE JADE CONSPIRACY                   [Actions]│
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ SCENE SELECTOR ───────────────────────────────────────────┐ │
│  │  Act 1: [1.1 ✓] [1.2 ✓] [1.3 ◐]                           │ │
│  │  Act 2: [2.1 ○] [2.2 ○] [2.3 ○] [2.4 ○]                   │ │
│  │  Act 3: [3.1 ○] [3.2 ○] [3.3 ○]                           │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ╔═══════════════════════════════════════════════════════════╗ │
│  ║  SCENE 1.3 — The First Test                               ║ │
│  ╠═══════════════════════════════════════════════════════════╣ │
│  ║                                                           ║ │
│  ║  ┌─ SCENE INFO ─────────────────────────────────────────┐ ║ │
│  ║  │  Location: ⬡ [LOC_JADE_PAVILION]                     │ ║ │
│  ║  │  Time: Evening                                        │ ║ │
│  ║  │  POV: ◆ [CHAR_MEI]                                    │ ║ │
│  ║  │  Characters: ◆ ■ ▲                                    │ ║ │
│  ║  │  Target Emotion: Anxious Anticipation (V:-0.1, A:0.7)│ ║ │
│  ║  └──────────────────────────────────────────────────────┘ ║ │
│  ║                                                           ║ │
│  ║  ┌─ BEATS ──────────────────────────────────────────────┐ ║ │
│  ║  │  1. Mei prepares for the evening's performance       │ ║ │
│  ║  │  2. The Emperor arrives unexpectedly                 │ ║ │
│  ║  │  3. Lin delivers a cryptic warning                   │ ║ │
│  ║  │  4. Mei must choose how to respond                   │ ║ │
│  ║  └──────────────────────────────────────────────────────┘ ║ │
│  ║                                                           ║ │
│  ║  ┌─ PROSE ──────────────────────────────────────────────┐ ║ │
│  ║  │                                                      │ ║ │
│  ║  │  The jade pavilion glowed amber in the fading       │ ║ │
│  ║  │  light as Mei adjusted the silk sleeve that         │ ║ │
│  ║  │  concealed the small blade strapped to her          │ ║ │
│  ║  │  forearm. Tonight would determine everything.       │ ║ │
│  ║  │                                                      │ ║ │
│  ║  │  She heard the rustle of robes behind her before    │ ║ │
│  ║  │  the shadow fell across the floor...                │ ║ │
│  ║  │                                                      │ ║ │
│  ║  │  [Currently writing... 342/800 words]               │ ║ │
│  ║  │                                                      │ ║ │
│  ║  └──────────────────────────────────────────────────────┘ ║ │
│  ║                                                           ║ │
│  ║  ┌─ QUALITY SCORE ──────────────────────────────────────┐ ║ │
│  ║  │  Voice Variance: ████████░░ 0.8                      │ ║ │
│  ║  │  Sensory Detail: ██████░░░░ 0.6                      │ ║ │
│  ║  │  Emotional Match: █████████░ 0.9                     │ ║ │
│  ║  │  Overall: ████████░░ 0.77                            │ ║ │
│  ║  └──────────────────────────────────────────────────────┘ ║ │
│  ║                                                           ║ │
│  ╚═══════════════════════════════════════════════════════════╝ │
│                                                                 │
│  [← Previous]  [Regenerate]  [Edit]  [Accept →]                │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Operator Panel (Expandable)

```
┌─────────────────────────────────────────────────────────────────┐
│  OPERATOR PANEL                                          [−]   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Guide this scene:                                             │
│  ┌─────────────────────────────────────────────────────────────┐
│  │ @idea Make the tension between Mei and Lin more subtle.    │
│  │ She should sense something is wrong but not be certain.    │
│  └─────────────────────────────────────────────────────────────┘
│                                                                 │
│  Context Mode:                                                 │
│  ○ Add Context (expand world details)                          │
│  ● Restrict Context (focus on essentials)                      │
│  ○ Neutral                                                     │
│                                                                 │
│  Emotional Override:                                           │
│  Current Target: Anxious Anticipation                          │
│  [Click 2D grid to adjust] ────────────────────────────────    │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3.7 Story Overview (`/stories/[id]`)

### Purpose
See complete story state, conflicts, and export options.

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  THE JADE CONSPIRACY — OVERVIEW                       [Actions] │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ PROGRESS ─────────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ████████████████████░░░░░░░░░░  67% Complete              │ │
│  │                                                             │ │
│  │  Outline: ✓ Complete    Scenes: 8/12 written               │ │
│  │  Words: 5,234 / 7,000   Est. remaining: $0.85              │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ QUICK NAV ────────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  [📝 Outline]  [✏️ Scenes]  [📊 Chronograph]  [📤 Export] │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ CAST ─────────────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐                 │ │
│  │  │ ◆ MEI    │  │ ■ EMPEROR│  │ ▲ LIN    │                 │ │
│  │  │          │  │          │  │          │                 │ │
│  │  │ ████████ │  │ ██████░░ │  │ █████░░░ │                 │ │
│  │  │ Arc: 78% │  │ Arc: 65% │  │ Arc: 52% │                 │ │
│  │  │          │  │          │  │          │                 │ │
│  │  │Transform │  │  Fall    │  │  Test    │                 │ │
│  │  └──────────┘  └──────────┘  └──────────┘                 │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ CONFLICT FLAGS ───────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ⚠️ Scene 2.3: Emotional jump too large (0.6 → -0.2)       │ │
│  │     [View] [Auto-fix] [Dismiss]                            │ │
│  │                                                             │ │
│  │  ⚠️ [PROP_JADE_SEAL] mentioned but not established         │ │
│  │     [View] [Auto-fix] [Dismiss]                            │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ AGENT TASKS ──────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  3 pending tasks                        [Run All] [View]   │ │
│  │  • Add Lin introduction in Act 1                           │ │
│  │  • Smooth emotional transition 2.2 → 2.3                   │ │
│  │  • Update rolling context for Act 3                        │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ COST SUMMARY ─────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  Outline spins:    $0.27  (3 spins)                        │ │
│  │  Scene writes:     $1.60  (8 scenes)                       │ │
│  │  Context compiles: $0.08  (8 compiles)                     │ │
│  │  ────────────────────────────                              │ │
│  │  Total spent:      $1.95                                   │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3.8 Export Page (`/stories/[id]/export`)

### Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  EXPORT — THE JADE CONSPIRACY                                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─ EXPORT FORMAT ────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  ● Prose (Clean text, no tags)                             │ │
│  │  ○ Screenplay (Industry format)                            │ │
│  │  ○ JSON (Full data export)                                 │ │
│  │  ○ Markdown                                                │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ INCLUDE OPTIONS ──────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  [✓] Scene headers                                         │ │
│  │  [✓] Act breaks                                            │ │
│  │  [ ] Character notes                                       │ │
│  │  [ ] Emotional annotations                                 │ │
│  │  [ ] World Bible summary                                   │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌─ PREVIEW ──────────────────────────────────────────────────┐ │
│  │                                                             │ │
│  │  THE JADE CONSPIRACY                                       │ │
│  │                                                             │ │
│  │  ACT ONE                                                   │ │
│  │                                                             │ │
│  │  SCENE 1                                                   │ │
│  │  Jade Pavilion — Evening                                   │ │
│  │                                                             │ │
│  │  The jade pavilion glowed amber in the fading light as    │ │
│  │  Mei adjusted the silk sleeve that concealed the small    │ │
│  │  blade strapped to her forearm...                         │ │
│  │                                                             │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  Word count: 5,234 words                                       │
│  Estimated reading time: 18 minutes                            │
│                                                                 │
│                               [Copy to Clipboard] [Download ↓] │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

# 4. COMPONENT LIBRARY

## 4.1 Core Components

### TagBadge

```typescript
// components/tags/TagBadge.tsx
interface TagBadgeProps {
  tag: string;                    // "[CHAR_MEI]"
  showSymbol?: boolean;           // Show entity symbol
  size?: 'sm' | 'md' | 'lg';
  onClick?: () => void;
}

// Renders as colored badge with category-specific styling
// Blue for CHAR_, Green for LOC_, etc.
```

### EntitySymbol

```typescript
// components/tags/EntitySymbol.tsx
interface EntitySymbolProps {
  symbol: string;                 // "◆"
  color: string;                  // "#4A90D9"
  size?: 'sm' | 'md' | 'lg';
  tooltip?: string;               // Entity name on hover
}
```

### EmotionalPoint2D

```typescript
// components/story/EmotionalPoint2D.tsx
interface EmotionalPoint2DProps {
  valence: number;                // -1 to +1
  arousal: number;                // 0 to 1
  stakes?: number;                // 0 to 1 (affects size)
  isTarget?: boolean;             // Is this the target or current?
  onClick?: (v: number, a: number) => void;
}

// Renders clickable 2D emotional grid
```

### OutlineCard

```typescript
// components/chronograph/OutlineCard.tsx
interface OutlineCardProps {
  card: {
    id: string;
    title: string;
    act: number;
    sceneNumber: number;
    primaryColor: string;
    entitySymbols: string[];
    stakesLevel: number;
    status: 'pending' | 'writing' | 'complete';
  };
  isSelected?: boolean;
  onClick?: () => void;
  onDoubleClick?: () => void;
}
```

### EntityLane

```typescript
// components/chronograph/EntityLane.tsx
interface EntityLaneProps {
  entity: {
    id: string;
    symbol: string;
    name: string;
    color: string;
  };
  points: Array<{
    position: number;             // 0 to 1
    color: string;
    emotionalLabel: string;
  }>;
  onPointClick?: (index: number) => void;
}
```

### ConflictFlag

```typescript
// components/story/ConflictFlag.tsx
interface ConflictFlagProps {
  conflict: {
    id: string;
    type: 'continuity' | 'emotional' | 'character' | 'timeline';
    description: string;
    severity: 'low' | 'medium' | 'high';
    sceneId?: string;
    entityTag?: string;
  };
  onAutoFix?: () => void;
  onDismiss?: () => void;
  onView?: () => void;
}
```

## 4.2 Layout Components

### Sidebar

```typescript
// components/layout/Sidebar.tsx
interface SidebarProps {
  items: Array<{
    icon: ReactNode;
    label: string;
    href: string;
    badge?: number;
  }>;
  collapsed?: boolean;
}
```

### StoryHeader

```typescript
// components/layout/StoryHeader.tsx
interface StoryHeaderProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  breadcrumbs?: Array<{ label: string; href: string }>;
}
```

### ProgressBar

```typescript
// components/ui/ProgressBar.tsx
interface ProgressBarProps {
  value: number;                  // 0 to 100
  color?: string;
  showLabel?: boolean;
  size?: 'sm' | 'md' | 'lg';
}
```

---

# 5. STATE MANAGEMENT

## 5.1 Stores

### storyStore.ts

```typescript
interface StoryState {
  // Current story
  currentStory: Story | null;
  stories: Story[];
  
  // Loading states
  isLoading: boolean;
  isCreating: boolean;
  
  // Actions
  fetchStories: () => Promise<void>;
  fetchStory: (id: string) => Promise<void>;
  createStory: (data: CreateStoryInput) => Promise<string>;
  updateStory: (id: string, data: Partial<Story>) => Promise<void>;
  deleteStory: (id: string) => Promise<void>;
}
```

### outlineStore.ts

```typescript
interface OutlineState {
  // Acts
  acts: Act[];
  currentAct: number;
  
  // Options (3 per act)
  actOptions: Record<number, ActOption[]>;
  selectedOption: Record<number, number>;
  
  // Operator mode
  operatorGuidance: string;
  contextMode: 'add' | 'restrict' | 'neutral';
  
  // Actions
  fetchActs: (storyId: string) => Promise<void>;
  generateOptions: (actNumber: number) => Promise<void>;
  selectOption: (actNumber: number, optionIndex: number) => void;
  approveAct: (actNumber: number) => Promise<void>;
  setOperatorGuidance: (guidance: string) => void;
}
```

### chronographStore.ts

```typescript
interface ChronographState {
  // View state
  viewMode: 'timeline' | 'entity-focus' | 'graph';
  selectedCard: string | null;
  selectedEntity: string | null;
  zoomLevel: number;
  showProjections: boolean;
  showRelationships: boolean;
  
  // Data
  entityProfiles: EntityProfile[];
  relationshipLines: RelationshipLine[];
  outlineCards: OutlineCard[];
  
  // Inference
  inferencePreview: InferenceResult | null;
  
  // Actions
  fetchChronographData: (storyId: string) => Promise<void>;
  selectCard: (cardId: string) => void;
  selectEntity: (entityId: string) => void;
  setViewMode: (mode: ViewMode) => void;
  setZoom: (level: number) => void;
  modifyCard: (cardId: string, changes: CardChanges) => Promise<InferenceResult>;
  applyInference: (result: InferenceResult) => Promise<void>;
}
```

### sceneStore.ts

```typescript
interface SceneState {
  // Scenes
  scenes: Scene[];
  currentScene: Scene | null;
  
  // Writing state
  isGenerating: boolean;
  generationProgress: number;
  
  // Quality
  qualityScore: QualityScore | null;
  
  // Actions
  fetchScenes: (storyId: string) => Promise<void>;
  selectScene: (sceneId: string) => void;
  generateScene: (sceneId: string) => Promise<void>;
  acceptScene: (sceneId: string) => Promise<void>;
  regenerateScene: (sceneId: string, guidance?: string) => Promise<void>;
}
```

---

# 6. COLOR SYSTEM

## 6.1 Entity Category Colors

```typescript
const CATEGORY_COLORS = {
  CHAR_: {
    primary: '#4A90D9',
    light: '#E3F2FD',
    dark: '#1565C0'
  },
  LOC_: {
    primary: '#7CB342',
    light: '#DCEDC8',
    dark: '#558B2F'
  },
  PROP_: {
    primary: '#FFB300',
    light: '#FFF8E1',
    dark: '#FF8F00'
  },
  POLITICAL_: {
    primary: '#E53935',
    light: '#FFEBEE',
    dark: '#C62828'
  },
  SPECIES_: {
    primary: '#8E24AA',
    light: '#F3E5F5',
    dark: '#6A1B9A'
  },
  BIOME_: {
    primary: '#00897B',
    light: '#E0F2F1',
    dark: '#00695C'
  },
  CELESTIAL_: {
    primary: '#3949AB',
    light: '#E8EAF6',
    dark: '#283593'
  },
  TECH_: {
    primary: '#F4511E',
    light: '#FBE9E7',
    dark: '#D84315'
  },
  STYLE_: {
    primary: '#D81B60',
    light: '#FCE4EC',
    dark: '#AD1457'
  },
  CULTURE_: {
    primary: '#6D4C41',
    light: '#EFEBE9',
    dark: '#4E342E'
  }
};
```

## 6.2 Emotional Color Mapping

```typescript
function getEmotionalColor(valence: number, arousal: number, stakes: number): string {
  // Hue from valence (-1 to +1 → 240 to 0)
  const hue = Math.round(((valence + 1) / 2) * -240 + 240);
  
  // Saturation from arousal (0 to 1 → 20% to 100%)
  const saturation = Math.round(20 + arousal * 80);
  
  // Lightness from stakes (0 to 1 → 30% to 70%)
  const lightness = Math.round(30 + stakes * 40);
  
  return `hsl(${hue}, ${saturation}%, ${lightness}%)`;
}
```

## 6.3 Status Colors

```typescript
const STATUS_COLORS = {
  pending: '#9E9E9E',
  writing: '#2196F3',
  complete: '#4CAF50',
  flagged: '#FF9800',
  error: '#F44336'
};
```

---

# 7. ANIMATIONS & TRANSITIONS

## 7.1 Page Transitions

```typescript
// Using Framer Motion
const pageVariants = {
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -20 }
};

const pageTransition = {
  type: 'tween',
  ease: 'anticipate',
  duration: 0.3
};
```

## 7.2 Card Animations

```typescript
const cardVariants = {
  initial: { scale: 0.9, opacity: 0 },
  animate: { scale: 1, opacity: 1 },
  hover: { scale: 1.02, boxShadow: '0 8px 30px rgba(0,0,0,0.12)' },
  tap: { scale: 0.98 }
};
```

## 7.3 Entity Lane Animations

```typescript
const lanePointVariants = {
  initial: { scale: 0, opacity: 0 },
  animate: (i: number) => ({
    scale: 1,
    opacity: 1,
    transition: { delay: i * 0.05 }
  }),
  hover: { scale: 1.3 }
};
```

---

# 8. RESPONSIVE BREAKPOINTS

```typescript
const breakpoints = {
  sm: '640px',   // Mobile landscape
  md: '768px',   // Tablet
  lg: '1024px',  // Desktop
  xl: '1280px',  // Large desktop
  '2xl': '1536px' // Extra large
};

// Chronograph requires lg+ for full functionality
// Mobile shows simplified timeline or card list
```

---

# 9. ACCESSIBILITY

## 9.1 Requirements

- All interactive elements keyboard accessible
- ARIA labels on icons and symbols
- Color not sole indicator (add patterns/icons)
- Focus indicators visible
- Screen reader announcements for state changes

## 9.2 Symbol Accessibility

```typescript
// Every entity symbol needs aria-label
<span 
  className="entity-symbol"
  aria-label={`${entityName} (${entityType})`}
  role="img"
>
  ◆
</span>
```

---

# 10. PERFORMANCE CONSIDERATIONS

## 10.1 Lazy Loading

- Chronograph loaded only when accessed
- Scene prose loaded on demand
- Heavy visualizations use dynamic imports

## 10.2 Optimistic Updates

- Card selection immediate
- Option selection immediate
- Regeneration shows skeleton

## 10.3 Caching

- Entity profiles cached per story
- Outline options cached per session
- Color calculations memoized

---

# SUMMARY

This document provides a complete frontend specification for Morpheus Script v2:

| Section | Contents |
|---------|----------|
| **Tech Stack** | Next.js 15, React 19, Zustand, Tailwind |
| **User Journey** | 9 phases from landing to export |
| **Pages** | 8 main pages with full layouts |
| **Components** | Core UI components with TypeScript interfaces |
| **State** | 4 main stores for story, outline, scene, chronograph |
| **Colors** | Entity categories, emotional mapping, status |
| **Animations** | Page transitions, card animations, lane animations |
| **Responsive** | Breakpoints and mobile considerations |
| **A11y** | Accessibility requirements |

The frontend is designed to:
1. Guide users through story creation naturally
2. Visualize complex narrative data simply
3. Enable precise story manipulation through Chronograph
4. Provide immediate feedback on all actions
5. Scale from short-form to feature-length productions
