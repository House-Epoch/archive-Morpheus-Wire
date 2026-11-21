# Project Greenlight — UI/UX & Design Improvements

**Date:** 2026-03-17  
**Focus:** Visual Design, Interaction Patterns, User Experience

---

## 1. Visual Design System

### 1.1 Current Design Analysis

The app uses a dark theme with:
- **Primary Color:** Green (`#39FF14` - neon green accent)
- **Background:** Zinc-based dark palette
- **Typography:** Inter font family
- **Components:** Radix UI primitives with Tailwind styling

### 1.2 Design System Gaps & Fixes

#### Issue 1.2.1: Inconsistent Color Usage

**Current Problem:**
- Hardcoded colors scattered throughout (`text-[#39FF14]`, `bg-green-500/15`)
- No semantic color tokens for states (success, warning, error)
- Inconsistent opacity values

**Fix:**
```css
/* globals.css - Design Tokens */
@layer base {
  :root {
    /* Semantic Colors */
    --color-success: 132 204 22;      /* lime-500 */
    --color-warning: 250 204 21;      /* yellow-400 */
    --color-error: 248 113 113;       /* red-400 */
    --color-info: 96 165 250;         /* blue-400 */
    --color-accent: 57 255 20;        /* #39FF14 - brand green */
    
    /* State Opacity Scale */
    --opacity-hover: 0.8;
    --opacity-disabled: 0.4;
    --opacity-pressed: 0.6;
  }
}

/* Usage in components */
.text-success { color: rgb(var(--color-success)); }
.bg-success-subtle { background-color: rgb(var(--color-success) / 0.15); }
```

**Priority:** High  
**Effort:** 1 day

---

#### Issue 1.2.2: Missing Elevation/Shadow System

**Current Problem:**
- Flat design without depth hierarchy
- Modals and popovers lack visual elevation
- No distinction between layered elements

**Fix:**
```css
/* Shadow tokens for depth hierarchy */
.shadow-1: 0 1px 2px 0 rgb(0 0 0 / 0.05);
.shadow-2: 0 1px 3px 0 rgb(0 0 0 / 0.1), 0 1px 2px -1px rgb(0 0 0 / 0.1);
.shadow-3: 0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1);
.shadow-4: 0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1);
.shadow-modal: 0 20px 25px -5px rgb(0 0 0 / 0.2), 0 8px 10px -6px rgb(0 0 0 / 0.1);

/* Usage */
.card { @apply shadow-2; }
.modal { @apply shadow-modal; }
.floating-action { @apply shadow-4; }
```

**Priority:** Medium  
**Effort:** 2 hours

---

#### Issue 1.2.3: Typography Scale Inconsistency

**Current Problem:**
- Mixed text sizes: `text-xs`, `text-sm`, `text-lg` used inconsistently
- No clear type hierarchy
- Line heights vary randomly

**Fix:**
```typescript
// Typography component system
interface TypographyProps {
  variant: 'display' | 'title' | 'subtitle' | 'body' | 'caption' | 'label';
  size?: 'sm' | 'md' | 'lg';
  weight?: 'normal' | 'medium' | 'semibold' | 'bold';
  children: React.ReactNode;
}

// Usage patterns
<Typography variant="display">Project Title</Typography>
<Typography variant="title" size="lg">Section Header</Typography>
<Typography variant="body" size="sm">Description text</Typography>
<Typography variant="label">Form Label</Typography>
```

**Typography Scale:**
| Variant | Size | Weight | Line Height | Usage |
|---------|------|--------|-------------|-------|
| display | 2rem (32px) | bold (700) | 1.2 | Page titles |
| title-lg | 1.5rem (24px) | semibold (600) | 1.3 | Major sections |
| title-md | 1.25rem (20px) | semibold (600) | 1.4 | Cards, modals |
| title-sm | 1.125rem (18px) | medium (500) | 1.4 | Subsections |
| body-lg | 1rem (16px) | normal (400) | 1.5 | Primary content |
| body-md | 0.875rem (14px) | normal (400) | 1.5 | Secondary content |
| body-sm | 0.75rem (12px) | normal (400) | 1.5 | Metadata |
| caption | 0.75rem (12px) | medium (500) | 1.4 | Labels, hints |
| label | 0.6875rem (11px) | semibold (600) | 1.2 | Uppercase labels |

**Priority:** Medium  
**Effort:** 1 day

---

## 2. Component Design Improvements

### 2.1 Buttons

#### Current Issues:
- Inconsistent padding (`p-1`, `p-1.5`, `p-2`, `px-3 py-2`)
- Mixed border radius (`rounded`, `rounded-md`)
- No clear button hierarchy

#### Improved Button System:
```typescript
interface ButtonProps {
  variant: 'primary' | 'secondary' | 'tertiary' | 'ghost' | 'danger';
  size: 'xs' | 'sm' | 'md' | 'lg';
  icon?: React.ComponentType;
  iconPosition?: 'left' | 'right';
  loading?: boolean;
  fullWidth?: boolean;
}
```

**Button Specifications:**

| Size | Height | Padding | Font Size | Icon Size |
|------|--------|---------|-----------|-----------|
| xs | 28px | px-2 py-1 | 12px | 14px |
| sm | 32px | px-3 py-1.5 | 12px | 16px |
| md | 40px | px-4 py-2 | 14px | 16px |
| lg | 48px | px-6 py-3 | 16px | 20px |

**Visual States:**
```css
.btn-primary {
  @apply bg-primary text-primary-foreground;
  @apply hover:brightness-110 active:brightness-90;
  @apply disabled:opacity-40 disabled:cursor-not-allowed;
}

.btn-secondary {
  @apply bg-secondary text-secondary-foreground border border-border;
  @apply hover:bg-secondary/80 active:bg-secondary/60;
}

.btn-ghost {
  @apply bg-transparent text-muted-foreground;
  @apply hover:bg-secondary hover:text-foreground;
}
```

---

### 2.2 Cards

#### Current Issues:
- Inconsistent border radius (`rounded-lg` vs `rounded-md`)
- Mixed padding values
- No hover states for interactive cards

#### Improved Card System:
```typescript
interface CardProps {
  variant?: 'default' | 'outlined' | 'elevated';
  padding?: 'none' | 'sm' | 'md' | 'lg';
  hoverable?: boolean;
  selected?: boolean;
  children: React.ReactNode;
}
```

**Card Design:**
```css
.card {
  @apply bg-card rounded-lg border border-border;
  @apply transition-shadow transition-colors duration-200;
}

.card-hoverable {
  @apply hover:shadow-3 hover:border-primary/30;
  @apply cursor-pointer;
}

.card-selected {
  @apply border-primary ring-1 ring-primary/50;
  @apply shadow-3;
}

/* Entity cards in World View */
.entity-card {
  @apply card card-hoverable overflow-hidden;
}

.entity-card-image {
  @apply aspect-[9/16] bg-muted relative;
}

.entity-card-content {
  @apply p-3 space-y-1;
}
```

---

### 2.3 Form Elements

#### Current Issues:
- No standardized input component
- Inconsistent focus states
- Missing error states

#### Improved Form System:
```typescript
interface InputProps {
  label?: string;
  error?: string;
  hint?: string;
  size?: 'sm' | 'md' | 'lg';
  variant?: 'default' | 'filled' | 'flushed';
  icon?: React.ComponentType;
}
```

**Input Design:**
```css
.input {
  @apply w-full bg-background border border-input rounded-md;
  @apply px-3 py-2 text-sm;
  @apply placeholder:text-muted-foreground;
  @apply focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary;
  @apply disabled:opacity-50 disabled:cursor-not-allowed;
  @apply transition-colors duration-150;
}

.input-error {
  @apply border-destructive focus:ring-destructive/30 focus:border-destructive;
}

.input-with-icon {
  @apply pl-10;
}

/* Label */
.form-label {
  @apply block text-sm font-medium text-foreground mb-1.5;
}

/* Error message */
.form-error {
  @apply mt-1.5 text-xs text-destructive flex items-center gap-1;
}

/* Hint text */
.form-hint {
  @apply mt-1.5 text-xs text-muted-foreground;
}
```

---

### 2.4 Navigation

#### Sidebar Improvements:

**Current Issues:**
- Collapse button awkwardly positioned
- No visual feedback on hover/active states
- Icons and text alignment issues

**Improved Sidebar:**
```typescript
// Sidebar with better visual hierarchy
<aside className="sidebar">
  {/* Header with collapse button */}
  <div className="sidebar-header">
    <ProjectSwitcher />
    <CollapseButton />
  </div>
  
  {/* Navigation with clear active states */}
  <nav className="sidebar-nav">
    <NavItem 
      icon={Globe}
      label="World"
      badge={entityCount}
      isActive={workspaceMode === 'world'}
      hasIndicator={hasRunningWorldProcess}
    />
    {/* ... */}
  </nav>
  
  {/* Bottom section for jobs */}
  <div className="sidebar-footer">
    <JobProgressStack />
  </div>
</aside>
```

**Nav Item Design:**
```css
.nav-item {
  @apply flex items-center gap-3 px-3 py-2.5 rounded-lg;
  @apply text-muted-foreground transition-all duration-150;
  @apply hover:bg-secondary/50 hover:text-foreground;
}

.nav-item-active {
  @apply bg-primary/10 text-primary;
  @apply font-medium;
}

.nav-item-indicator {
  @apply absolute -top-0.5 -right-0.5 w-2 h-2;
  @apply bg-primary rounded-full;
  @apply animate-pulse-gentle;
}
```

---

## 3. Layout & Spacing

### 3.1 Spacing System

#### Current Issues:
- Arbitrary spacing values
- Inconsistent gaps between elements
- No vertical rhythm

#### Standardized Spacing:
```css
/* 4px base grid */
.space-1: 4px   /* xs */
.space-2: 8px   /* sm */
.space-3: 12px  /* md-sm */
.space-4: 16px  /* md */
.space-5: 20px  /* md-lg */
.space-6: 24px  /* lg */
.space-8: 32px  /* xl */
.space-10: 40px /* 2xl */
.space-12: 48px /* 3xl */
```

**Section Spacing:**
```css
.section-sm { @apply py-4; }
.section-md { @apply py-6; }
.section-lg { @apply py-8; }
.section-xl { @apply py-12; }
```

---

### 3.2 Grid System

#### Entity Grid (World View):
```typescript
// Responsive grid with zoom control
<EntityGrid 
  columns={zoomLevel} // 2-6 columns
  gap="gap-4"
>
  {entities.map(entity => (
    <EntityCard 
      key={entity.tag}
      size={getCardSize(zoomLevel)} // Adjusts padding, image ratio
    />
  ))}
</EntityGrid>
```

**Card Sizing Based on Zoom:**
| Zoom Level | Columns | Card Aspect | Info Visibility |
|------------|---------|-------------|-----------------|
| 2 | 2 | 3:4 | Full |
| 3 | 3 | 3:4 | Full |
| 4 | 4 | 2:3 | Compact |
| 5 | 5 | 9:16 | Minimal |
| 6 | 6 | 9:16 | Icon only |

---

## 4. Interaction Patterns

### 4.1 Micro-interactions

#### Hover States:
```css
/* Scale on hover for cards */
.interactive-card {
  @apply transition-transform duration-200 ease-out;
}
.interactive-card:hover {
  @apply scale-[1.02];
}

/* Color shift for buttons */
.btn-transition {
  @apply transition-all duration-150;
}

/* Subtle lift effect */
.hover-lift:hover {
  @apply -translate-y-0.5 shadow-3;
}
```

#### Active/Pressed States:
```css
/* Scale down on press */
.pressable:active {
  @apply scale-[0.98];
}

/* Background darken */
.btn:active {
  @apply brightness-90;
}
```

#### Focus States:
```css
/* Consistent focus ring */
.focus-ring:focus-visible {
  @apply outline-none ring-2 ring-primary/50 ring-offset-2 ring-offset-background;
}

/* For keyboard navigation */
.focus-visible-only:focus:not(:focus-visible) {
  @apply outline-none ring-0;
}
```

---

### 4.2 Loading States

#### Skeleton Loading:
```typescript
// Current skeleton is good, but needs variants
interface SkeletonProps {
  variant: 'text' | 'circular' | 'rectangular' | 'card' | 'avatar';
  width?: string | number;
  height?: string | number;
  lines?: number; // For text
}
```

**Skeleton Variants:**
```css
.skeleton-text {
  @apply h-4 rounded;
  @apply skeleton-shimmer;
}

.skeleton-card {
  @apply rounded-lg;
  @apply skeleton-shimmer;
}

.skeleton-circle {
  @apply rounded-full;
  @apply skeleton-shimmer;
}

/* Shimmer animation */
.skeleton-shimmer {
  background: linear-gradient(
    90deg,
    hsl(var(--secondary)) 25%,
    hsl(var(--secondary) / 0.5) 50%,
    hsl(var(--secondary)) 75%
  );
  background-size: 200% 100%;
  animation: shimmer 1.5s ease-in-out infinite;
}
```

#### Progress Indicators:
```typescript
interface ProgressProps {
  variant: 'linear' | 'circular' | 'steps';
  value: number; // 0-100
  size?: 'sm' | 'md' | 'lg';
  showLabel?: boolean;
  animated?: boolean;
}
```

---

### 4.3 Empty States

#### Standardized Empty State Component:
```typescript
interface EmptyStateProps {
  icon: React.ComponentType;
  title: string;
  description?: string;
  action?: {
    label: string;
    onClick: () => void;
    variant?: ButtonProps['variant'];
  };
  secondaryAction?: {
    label: string;
    onClick: () => void;
  };
  learnMore?: string; // URL to help docs
}
```

**Empty State Design:**
```css
.empty-state {
  @apply flex flex-col items-center justify-center;
  @apply text-center p-8 max-w-md mx-auto;
}

.empty-state-icon {
  @apply w-16 h-16 rounded-2xl;
  @apply bg-primary/10 text-primary;
  @apply flex items-center justify-center mb-4;
}

.empty-state-title {
  @apply text-lg font-semibold text-foreground mb-2;
}

.empty-state-description {
  @apply text-sm text-muted-foreground mb-6;
}
```

**Usage Examples:**
```tsx
// World view - no entities yet
<EmptyState
  icon={Globe}
  title="Building your world..."
  description="Characters, locations, and props are being extracted"
  action={{
    label: "Refresh",
    onClick: loadWorld,
    variant: 'secondary'
  }}
/>

// Produce view - no production run
<EmptyState
  icon={Clapperboard}
  title="Ready to Produce"
  description="Transform your world into a storyboard, comic, or video"
  action={{
    label: "Start Production",
    onClick: () => setFormatPickerOpen(true),
    variant: 'primary'
  }}
/>
```

---

## 5. Specific View Improvements

### 5.1 World View

#### Entity Card Redesign:
```typescript
interface EntityCardProps {
  entity: WorldEntity;
  type: 'character' | 'location' | 'prop';
  size: 'compact' | 'normal' | 'detailed';
  hasImage: boolean;
  isGenerating: boolean;
  onClick: () => void;
  onGenerateImage: () => void;
}
```

**Card Layout:**
```
┌─────────────────────────┐
│  ┌─────────────────┐    │
│  │                 │    │ ← Image area (9:16 or 3:4)
│  │   [Image or     │    │
│  │    Placeholder] │    │
│  │                 │    │
│  └─────────────────┘    │
│  TAG_NAME               │ ← Tag (uppercase, small)
│  Entity Name            │ ← Name (truncate)
│  Brief description...   │ ← Description (1-2 lines)
└─────────────────────────┘
```

**Image Placeholder States:**
1. **No image:** Solid color background with icon + "Generate" button
2. **Generating:** Skeleton with progress indicator
3. **Error:** Error icon with retry button
4. **Has image:** Image with subtle hover overlay for actions

---

### 5.2 Timeline/Lucidboard

#### Timeline Improvements:

**Current Issues:**
- Clips lack visual distinction between states
- Playhead can be hard to see
- No visual feedback during drag operations

**Improved Timeline Clip:**
```css
.timeline-clip {
  @apply relative rounded-md overflow-hidden;
  @apply border-2 transition-all duration-150;
  @apply border-transparent;
}

/* States */
.timeline-clip-idle {
  @apply bg-card border-border;
}

.timeline-clip-selected {
  @apply border-primary ring-2 ring-primary/20;
  @apply shadow-2;
}

.timeline-clip-generating {
  @apply border-warning;
  @apply animate-pulse-gentle;
}

.timeline-clip-complete {
  @apply border-success;
}

.timeline-clip-error {
  @apply border-destructive;
}

/* Trim handles */
.trim-handle {
  @apply absolute top-0 bottom-0 w-2 cursor-ew-resize;
  @apply bg-primary/0 hover:bg-primary/50;
  @apply transition-colors duration-150;
}
```

**Playhead Enhancement:**
```css
.playhead {
  @apply absolute top-0 bottom-0 w-0.5;
  @apply bg-primary;
  @apply shadow-[0_0_8px_rgba(57,255,20,0.6)];
}

.playhead-head {
  @apply absolute -top-1 -translate-x-1/2;
  @apply w-3 h-3 rounded-full bg-primary;
  @apply border-2 border-background;
}
```

---

### 5.3 Modal System

#### Modal Improvements:

**Current Issues:**
- Modals vary in size and layout
- No consistent header/footer pattern
- Close button placement varies

**Standardized Modal:**
```typescript
interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  size?: 'sm' | 'md' | 'lg' | 'xl' | 'full';
  footer?: React.ReactNode;
  closeOnOverlayClick?: boolean;
  showCloseButton?: boolean;
}
```

**Modal Layout:**
```
┌─────────────────────────────────────┐
│  Title                    [X]       │ ← Header (fixed)
│  Optional description text          │
├─────────────────────────────────────┤
│                                     │
│           Content Area              │ ← Scrollable
│                                     │
├─────────────────────────────────────┤
│  [Cancel]              [Primary]    │ ← Footer (optional)
└─────────────────────────────────────┘
```

**Modal Sizes:**
| Size | Width | Usage |
|------|-------|-------|
| sm | 400px | Confirmations, alerts |
| md | 500px | Forms, settings |
| lg | 600px | Wizards, multi-step |
| xl | 800px | Large forms, previews |
| full | 90vw | Full-screen workflows |

---

## 6. Animation & Motion

### 6.1 Page Transitions

```css
/* View transition animation */
.page-transition-enter {
  @apply opacity-0 translate-y-2;
}
.page-transition-enter-active {
  @apply opacity-100 translate-y-0;
  @apply transition-all duration-300 ease-out;
}
.page-transition-exit {
  @apply opacity-100 translate-y-0;
}
.page-transition-exit-active {
  @apply opacity-0 translate-y-2;
  @apply transition-all duration-200 ease-in;
}
```

### 6.2 List Animations

```css
/* Staggered list entrance */
.list-item-enter {
  @apply opacity-0 translate-x-[-10px];
}
.list-item-enter-active {
  @apply opacity-100 translate-x-0;
  @apply transition-all duration-200;
}

/* Item removal */
.list-item-exit {
  @apply opacity-100;
}
.list-item-exit-active {
  @apply opacity-0 translate-x-[10px];
  @apply transition-all duration-150;
}
```

### 6.3 Micro-animations

```css
/* Success checkmark */
@keyframes checkmark-draw {
  0% { stroke-dashoffset: 100; }
  100% { stroke-dashoffset: 0; }
}

/* Shake for errors */
@keyframes shake {
  0%, 100% { transform: translateX(0); }
  25% { transform: translateX(-4px); }
  75% { transform: translateX(4px); }
}

/* Pulse for attention */
@keyframes attention-pulse {
  0%, 100% { 
    box-shadow: 0 0 0 0 rgba(57, 255, 20, 0.4);
  }
  50% { 
    box-shadow: 0 0 0 8px rgba(57, 255, 20, 0);
  }
}
```

---

## 7. Responsive Design

### 7.1 Breakpoints

```typescript
const breakpoints = {
  sm: '640px',   // Mobile landscape
  md: '768px',   // Tablet
  lg: '1024px',  // Desktop
  xl: '1280px',  // Large desktop
  '2xl': '1536px' // Extra large
};
```

### 7.2 Mobile Considerations

**Touch Targets:**
- Minimum 44x44px for buttons
- Minimum 48px height for inputs
- Increased spacing between interactive elements

**Timeline Mobile Adaptation:**
```css
@media (max-width: 768px) {
  .timeline {
    @apply overflow-x-auto;
    @apply snap-x snap-mandatory;
  }
  
  .timeline-clip {
    @apply snap-center;
    @apply min-w-[120px];
  }
  
  /* Bottom sheet for detail panel */
  .detail-panel {
    @apply fixed bottom-0 left-0 right-0;
    @apply max-h-[60vh];
    @apply rounded-t-xl;
  }
}
```

---

## 8. Dark Mode Refinements

### 8.1 Contrast Improvements

**Current Issues:**
- Some text has insufficient contrast
- Muted foreground can be too muted
- Hard to distinguish disabled states

**Improved Color Scale:**
```css
/* Foreground scale for dark mode */
.text-primary:       #fafafa;  /* Primary content - white */
.text-secondary:     #e4e4e4;  /* Secondary content */
.text-tertiary:      #a3a3a3;  /* Tertiary content (was muted) */
.text-quaternary:    #737373;  /* Disabled, placeholders */
.text-disabled:      #525252;  /* Fully disabled */
```

### 8.2 Accent Color Usage

**Brand Green (#39FF14) Guidelines:**
- Use sparingly for primary actions only
- Never use for large backgrounds (causes eye strain)
- Always ensure 4.5:1 contrast ratio when used for text
- Use at reduced opacity for glow effects

---

## 9. Implementation Roadmap

### Phase 1: Foundation (Week 1)

| Task | Priority | Effort |
|------|----------|--------|
| Set up design tokens (colors, spacing) | High | 4 hours |
| Create Typography component | High | 4 hours |
| Standardize Button component | High | 4 hours |
| Add shadow/elevation system | Medium | 2 hours |

### Phase 2: Components (Week 2)

| Task | Priority | Effort |
|------|----------|--------|
| Create Card component system | High | 6 hours |
| Create Input/Form components | High | 6 hours |
| Create EmptyState component | Medium | 3 hours |
| Create standardized Modal | Medium | 4 hours |

### Phase 3: Views (Week 3)

| Task | Priority | Effort |
|------|----------|--------|
| Redesign World View entity cards | Medium | 8 hours |
| Improve Timeline visuals | Medium | 6 hours |
| Add loading skeletons | Medium | 4 hours |
| Refine Empty States | Low | 3 hours |

### Phase 4: Polish (Week 4)

| Task | Priority | Effort |
|------|----------|--------|
| Add micro-interactions | Low | 6 hours |
| Implement page transitions | Low | 4 hours |
| Mobile responsiveness | Medium | 8 hours |
| Dark mode refinements | Low | 4 hours |

---

## 10. Quick Wins (Immediate)

These can be done in 1-2 hours each:

1. **Unify border radius** - Use `rounded-lg` (8px) as standard
2. **Standardize button padding** - `px-4 py-2` for default buttons
3. **Add hover states** to all interactive cards
4. **Improve contrast** on muted text (change from `text-zinc-500` to `text-zinc-400`)
5. **Add shadow to modals** for depth
6. **Consistent focus rings** on all focusable elements
7. **Add empty states** to World and Produce views
8. **Improve playhead visibility** with glow effect

---

## Appendix: Before/After Examples

### Example 1: Entity Card

**Before:**
```tsx
<div className="bg-card rounded-lg border border-border overflow-hidden">
  <div className="aspect-[9/16] bg-muted" />
  <div className="p-3">
    <span className="text-xs text-zinc-500">{tag}</span>
    <p className="text-sm font-medium truncate">{name}</p>
  </div>
</div>
```

**After:**
```tsx
<Card 
  variant="outlined" 
  hoverable 
  className="group overflow-hidden"
>
  <AspectRatio ratio={9/16}>
    <EntityImage 
      src={imageUrl}
      placeholder={!hasImage}
      action={!hasImage ? 'generate' : undefined}
    />
  </AspectRatio>
  <CardContent padding="md" className="space-y-1">
    <Typography variant="label" className="text-tertiary uppercase">
      {tag}
    </Typography>
    <Typography variant="body" size="sm" weight="medium" truncate>
      {name}
    </Typography>
  </CardContent>
</Card>
```

### Example 2: Empty State

**Before:**
```tsx
<div className="text-center">
  <Globe className="h-8 w-8 mx-auto" />
  <h3>World</h3>
  <p>Your characters, locations, and props live here</p>
</div>
```

**After:**
```tsx
<EmptyState
  icon={Globe}
  title="Building your world..."
  description="Characters, locations, and props are being extracted from your script."
  action={{
    label: "Refresh",
    onClick: loadWorld,
    variant: 'secondary'
  }}
  state={isLoading ? 'loading' : 'empty'}
/>
```

---

*This document provides specific, actionable design improvements with code examples for immediate implementation.*
