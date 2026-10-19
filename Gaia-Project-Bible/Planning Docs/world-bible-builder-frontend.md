# World Bible Builder - Frontend Structure

## Tech Stack

- **Framework:** Next.js 16 (App Router)
- **React:** 19
- **TypeScript:** 5
- **Styling:** Tailwind CSS 4
- **Components:** Radix UI primitives
- **State:** Zustand
- **Icons:** Lucide React
- **Forms:** React Hook Form + Zod
- **API:** Fetch with SWR for caching

---

## Directory Structure

```
/frontend
├── app/
│   ├── layout.tsx                          # Root layout
│   ├── page.tsx                            # Landing / project list
│   ├── globals.css                         # Global styles
│   │
│   ├── (auth)/
│   │   ├── login/page.tsx                  # Login page
│   │   ├── signup/page.tsx                 # Signup page
│   │   └── layout.tsx                      # Auth layout
│   │
│   ├── project/
│   │   ├── new/page.tsx                    # New project creation
│   │   │
│   │   └── [projectId]/
│   │       ├── page.tsx                    # Project dashboard
│   │       ├── layout.tsx                  # Project layout (sidebar)
│   │       │
│   │       ├── input/page.tsx              # Story input phase
│   │       ├── discovery/page.tsx          # Entity discovery/curation
│   │       ├── world-config/page.tsx       # World config editor
│   │       │
│   │       ├── entity/
│   │       │   └── [entityId]/
│   │       │       ├── page.tsx            # Entity profile page
│   │       │       ├── foundation/page.tsx # Foundation flow
│   │       │       └── history/page.tsx    # Version history
│   │       │
│   │       ├── cascade/page.tsx            # Cascade review page
│   │       └── export/page.tsx             # Export page
│   │
│   └── api/
│       └── [...placeholder].ts             # API routes if needed
│
├── components/
│   ├── ui/                                 # Base UI components (Radix)
│   │   ├── button.tsx
│   │   ├── card.tsx
│   │   ├── dialog.tsx
│   │   ├── dropdown-menu.tsx
│   │   ├── input.tsx
│   │   ├── label.tsx
│   │   ├── modal.tsx
│   │   ├── progress.tsx
│   │   ├── select.tsx
│   │   ├── tabs.tsx
│   │   ├── textarea.tsx
│   │   ├── toast.tsx
│   │   └── tooltip.tsx
│   │
│   ├── layout/
│   │   ├── Header.tsx                      # App header
│   │   ├── Sidebar.tsx                     # Project sidebar
│   │   ├── AttentionSidebar.tsx            # Needs attention panel
│   │   └── Footer.tsx
│   │
│   ├── project/
│   │   ├── ProjectCard.tsx                 # Project list card
│   │   ├── ProjectList.tsx                 # Project list container
│   │   ├── CreateProjectForm.tsx           # New project form
│   │   └── ProjectHeader.tsx               # Project page header
│   │
│   ├── input/
│   │   ├── StoryInputForm.tsx              # Main input form
│   │   ├── FileDropzone.tsx                # File upload zone
│   │   ├── RichnessIndicator.tsx           # Richness score display
│   │   └── InputPreview.tsx                # Preview of pasted text
│   │
│   ├── discovery/
│   │   ├── DiscoveryLayout.tsx             # Discovery page layout
│   │   ├── ExtractedEntityCard.tsx         # Single extracted entity
│   │   ├── EntityCategoryGroup.tsx         # Grouped entities
│   │   ├── EntityActions.tsx               # Accept/reject/rename/merge
│   │   ├── AddEntityModal.tsx              # Manual add modal
│   │   ├── SpeculateModal.tsx              # Speculation modal
│   │   └── WorldConfigPreview.tsx          # World config summary
│   │
│   ├── world-config/
│   │   ├── WorldConfigEditor.tsx           # Full config editor
│   │   ├── ConfigField.tsx                 # Single config field
│   │   └── ConfigPreview.tsx               # Preview card
│   │
│   ├── foundation/
│   │   ├── FoundationFlow.tsx              # Main foundation container
│   │   ├── ContextPreview.tsx              # What we know preview
│   │   ├── ProposalCard.tsx                # Single proposal display
│   │   ├── ProposalGrid.tsx                # 3-proposal layout
│   │   ├── ProposalSelector.tsx            # Selection UI
│   │   ├── MergeBuilder.tsx                # Cherry-pick merge UI
│   │   ├── CustomInputForm.tsx             # Custom text input
│   │   ├── UserGuidanceInput.tsx           # Guidance text field
│   │   └── SynthesisProgress.tsx           # Synthesis loading state
│   │
│   ├── profile/
│   │   ├── ProfilePage.tsx                 # Main profile container
│   │   ├── ProfileTabs.tsx                 # Tab navigation
│   │   ├── ProfileTab.tsx                  # Single tab content
│   │   ├── FieldDisplay.tsx                # Field value display
│   │   ├── FieldEditor.tsx                 # Field edit modal
│   │   ├── FieldInferButton.tsx            # [🤖] button
│   │   ├── SectionInference.tsx            # Section inference UI
│   │   ├── InferenceStream.tsx             # Streaming inference display
│   │   ├── InferencePreview.tsx            # Preview before accept
│   │   ├── StaleFieldBadge.tsx             # Stale indicator
│   │   ├── CompletionIndicator.tsx         # Tab completion %
│   │   └── QuickActions.tsx                # Infer All, etc.
│   │
│   ├── cascade/
│   │   ├── CascadeSidebar.tsx              # Sidebar notifications
│   │   ├── CascadeNotification.tsx         # Single notification
│   │   ├── CascadeReviewPage.tsx           # Full review page
│   │   ├── CascadeAction.tsx               # Action buttons
│   │   └── CascadeBulkActions.tsx          # Bulk action bar
│   │
│   ├── dashboard/
│   │   ├── DashboardLayout.tsx             # Dashboard container
│   │   ├── OverallProgress.tsx             # Overall % bar
│   │   ├── WorldConfigCard.tsx             # World config summary
│   │   ├── CategorySection.tsx             # Collapsible category
│   │   ├── EntityCard.tsx                  # Entity summary card
│   │   ├── QuickActionsBar.tsx             # Dashboard actions
│   │   └── SearchFilter.tsx                # Search and filter
│   │
│   ├── export/
│   │   ├── ExportPage.tsx                  # Export page container
│   │   ├── ShowcaseSection.tsx             # Top entities showcase
│   │   ├── FormatSelector.tsx              # Format radio buttons
│   │   ├── SubsetSelector.tsx              # Subset checkboxes
│   │   ├── ExportPreview.tsx               # JSON/MD preview
│   │   ├── DownloadButton.tsx              # Download trigger
│   │   └── IncompleteWarning.tsx           # Incomplete modal
│   │
│   ├── import/
│   │   ├── ImportUpload.tsx                # File upload
│   │   ├── ImportValidation.tsx            # Validation results
│   │   └── ImportConfirm.tsx               # Confirm creation
│   │
│   ├── history/
│   │   ├── VersionHistory.tsx              # Version list
│   │   ├── VersionEntry.tsx                # Single version
│   │   └── RestoreConfirm.tsx              # Restore confirmation
│   │
│   └── shared/
│       ├── LoadingSpinner.tsx
│       ├── ErrorBoundary.tsx
│       ├── EmptyState.tsx
│       ├── ConfirmDialog.tsx
│       ├── TagBadge.tsx                    # [CHAR_MEI] display
│       ├── CategoryIcon.tsx                # Category icons
│       ├── ProgressBar.tsx
│       └── StatusBadge.tsx
│
├── stores/
│   ├── authStore.ts                        # Auth state
│   ├── projectStore.ts                     # Current project
│   ├── entityStore.ts                      # Entity state
│   ├── proposalStore.ts                    # Proposal state
│   ├── inferenceStore.ts                   # Inference state
│   ├── cascadeStore.ts                     # Cascade notifications
│   └── uiStore.ts                          # UI state (modals, etc.)
│
├── hooks/
│   ├── useAuth.ts                          # Auth hook
│   ├── useProject.ts                       # Project data hook
│   ├── useEntity.ts                        # Entity data hook
│   ├── useProposals.ts                     # Proposal generation
│   ├── useInference.ts                     # Inference hook
│   ├── useCascades.ts                      # Cascade hook
│   ├── useExport.ts                        # Export hook
│   ├── useVersionHistory.ts                # Version history
│   └── useDebounce.ts                      # Utility hook
│
├── lib/
│   ├── api/
│   │   ├── client.ts                       # API client setup
│   │   ├── projects.ts                     # Project API calls
│   │   ├── entities.ts                     # Entity API calls
│   │   ├── extraction.ts                   # Extraction API calls
│   │   ├── discovery.ts                    # Discovery API calls
│   │   ├── foundation.ts                   # Foundation API calls
│   │   ├── profile.ts                      # Profile API calls
│   │   ├── cascade.ts                      # Cascade API calls
│   │   ├── export.ts                       # Export API calls
│   │   └── import.ts                       # Import API calls
│   │
│   ├── supabase/
│   │   ├── client.ts                       # Supabase browser client
│   │   └── server.ts                       # Supabase server client
│   │
│   ├── utils/
│   │   ├── cn.ts                           # Class name utility
│   │   ├── formatters.ts                   # Display formatters
│   │   ├── validators.ts                   # Validation helpers
│   │   └── tag-utils.ts                    # Tag parsing
│   │
│   └── constants/
│       ├── categories.ts                   # Category definitions
│       ├── fields.ts                       # Field schemas per category
│       └── routes.ts                       # Route constants
│
├── types/
│   ├── project.ts                          # Project types
│   ├── entity.ts                           # Entity types
│   ├── field.ts                            # Field types
│   ├── proposal.ts                         # Proposal types
│   ├── cascade.ts                          # Cascade types
│   ├── export.ts                           # Export types
│   └── api.ts                              # API response types
│
├── styles/
│   └── globals.css                         # Tailwind + custom
│
├── public/
│   ├── icons/
│   └── images/
│
├── next.config.js
├── tailwind.config.js
├── tsconfig.json
├── package.json
└── .env.local.example
```

---

## Root Layout

```tsx
// app/layout.tsx

import { Inter } from 'next/font/google'
import { Toaster } from '@/components/ui/toast'
import { AuthProvider } from '@/components/providers/AuthProvider'
import './globals.css'

const inter = Inter({ subsets: ['latin'] })

export const metadata = {
  title: 'World Bible Builder',
  description: 'Agentic world-building for narrative projects',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body className={inter.className}>
        <AuthProvider>
          {children}
          <Toaster />
        </AuthProvider>
      </body>
    </html>
  )
}
```

---

## Landing Page / Project List

```tsx
// app/page.tsx

import { redirect } from 'next/navigation'
import { createServerClient } from '@/lib/supabase/server'
import { ProjectList } from '@/components/project/ProjectList'
import { Header } from '@/components/layout/Header'
import { Button } from '@/components/ui/button'
import Link from 'next/link'

export default async function HomePage() {
  const supabase = createServerClient()
  const { data: { user } } = await supabase.auth.getUser()
  
  if (!user) {
    redirect('/login')
  }
  
  return (
    <div className="min-h-screen bg-gray-50">
      <Header />
      
      <main className="max-w-7xl mx-auto px-4 py-8">
        <div className="flex justify-between items-center mb-8">
          <div>
            <h1 className="text-3xl font-bold text-gray-900">
              Your World Bibles
            </h1>
            <p className="text-gray-600 mt-1">
              Create and manage your narrative universes
            </p>
          </div>
          
          <Link href="/project/new">
            <Button size="lg">
              + New World Bible
            </Button>
          </Link>
        </div>
        
        <ProjectList userId={user.id} />
      </main>
    </div>
  )
}
```

---

## Project Dashboard

```tsx
// app/project/[projectId]/page.tsx

import { notFound } from 'next/navigation'
import { getProject, getProjectEntities } from '@/lib/api/projects'
import { getCascadeSummary } from '@/lib/api/cascade'
import { DashboardLayout } from '@/components/dashboard/DashboardLayout'
import { OverallProgress } from '@/components/dashboard/OverallProgress'
import { WorldConfigCard } from '@/components/dashboard/WorldConfigCard'
import { CategorySection } from '@/components/dashboard/CategorySection'
import { QuickActionsBar } from '@/components/dashboard/QuickActionsBar'
import { AttentionSidebar } from '@/components/layout/AttentionSidebar'

interface Props {
  params: { projectId: string }
}

export default async function ProjectDashboard({ params }: Props) {
  const project = await getProject(params.projectId)
  
  if (!project) {
    notFound()
  }
  
  const entities = await getProjectEntities(params.projectId)
  const cascades = await getCascadeSummary(params.projectId)
  
  // Group entities by category
  const entitiesByCategory = entities.reduce((acc, entity) => {
    const cat = entity.category_prefix
    if (!acc[cat]) acc[cat] = []
    acc[cat].push(entity)
    return acc
  }, {} as Record<string, typeof entities>)
  
  // Category display order
  const categoryOrder = [
    'CHAR_', 'LOC_', 'PROP_', 'POLITICAL_',
    'SPECIES_', 'BIOME_', 'CELESTIAL_',
    'TECH_', 'STYLE_', 'CULTURE_'
  ]
  
  return (
    <DashboardLayout
      sidebar={
        <AttentionSidebar
          projectId={params.projectId}
          cascadeSummary={cascades}
          entities={entities}
        />
      }
    >
      {/* Header */}
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">
            {project.name}
          </h1>
          {project.description && (
            <p className="text-gray-600 mt-1">{project.description}</p>
          )}
        </div>
        <QuickActionsBar projectId={params.projectId} />
      </div>
      
      {/* Overall Progress */}
      <OverallProgress
        completion={project.overall_completion}
        entityCount={project.entity_count}
      />
      
      {/* World Config Card */}
      <WorldConfigCard
        config={project.world_config}
        projectId={params.projectId}
      />
      
      {/* Entity Categories */}
      <div className="space-y-4 mt-6">
        {categoryOrder.map(prefix => {
          const categoryEntities = entitiesByCategory[prefix] || []
          if (categoryEntities.length === 0) return null
          
          return (
            <CategorySection
              key={prefix}
              prefix={prefix}
              entities={categoryEntities}
              projectId={params.projectId}
            />
          )
        })}
      </div>
    </DashboardLayout>
  )
}
```

---

## Story Input Page

```tsx
// app/project/[projectId]/input/page.tsx

'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { StoryInputForm } from '@/components/input/StoryInputForm'
import { FileDropzone } from '@/components/input/FileDropzone'
import { RichnessIndicator } from '@/components/input/RichnessIndicator'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { analyzeInput, extractEntities } from '@/lib/api/extraction'
import { useProjectStore } from '@/stores/projectStore'

interface Props {
  params: { projectId: string }
}

export default function InputPage({ params }: Props) {
  const router = useRouter()
  const [inputText, setInputText] = useState('')
  const [inputType, setInputType] = useState<'synopsis' | 'script'>('synopsis')
  const [richness, setRichness] = useState<any>(null)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [isExtracting, setIsExtracting] = useState(false)
  
  const handleTextChange = async (text: string) => {
    setInputText(text)
    
    // Debounced richness analysis
    if (text.length > 100) {
      setIsAnalyzing(true)
      try {
        const analysis = await analyzeInput(params.projectId, text)
        setRichness(analysis)
      } finally {
        setIsAnalyzing(false)
      }
    }
  }
  
  const handleFileUpload = async (file: File) => {
    const text = await file.text()
    setInputText(text)
    
    // Detect type from extension
    if (file.name.endsWith('.fountain')) {
      setInputType('script')
    }
    
    // Analyze
    handleTextChange(text)
  }
  
  const handleExtract = async () => {
    setIsExtracting(true)
    try {
      await extractEntities(params.projectId, inputText, inputType)
      router.push(`/project/${params.projectId}/discovery`)
    } finally {
      setIsExtracting(false)
    }
  }
  
  return (
    <div className="max-w-4xl mx-auto p-6">
      <h1 className="text-2xl font-bold mb-2">Story Input</h1>
      <p className="text-gray-600 mb-6">
        Paste your story synopsis, script, or upload a file. We'll extract
        the entities to build your world bible.
      </p>
      
      <Tabs defaultValue="paste" className="mb-6">
        <TabsList>
          <TabsTrigger value="paste">Paste Text</TabsTrigger>
          <TabsTrigger value="upload">Upload File</TabsTrigger>
        </TabsList>
        
        <TabsContent value="paste">
          <StoryInputForm
            value={inputText}
            onChange={handleTextChange}
            inputType={inputType}
            onTypeChange={setInputType}
          />
        </TabsContent>
        
        <TabsContent value="upload">
          <FileDropzone onUpload={handleFileUpload} />
        </TabsContent>
      </Tabs>
      
      {/* Richness Indicator */}
      {richness && (
        <RichnessIndicator
          richness={richness}
          isAnalyzing={isAnalyzing}
        />
      )}
      
      {/* Extract Button */}
      <div className="flex justify-end mt-6">
        <Button
          size="lg"
          onClick={handleExtract}
          disabled={!inputText || isExtracting}
        >
          {isExtracting ? 'Extracting...' : 'Extract Entities →'}
        </Button>
      </div>
    </div>
  )
}
```

---

## Entity Discovery Page

```tsx
// app/project/[projectId]/discovery/page.tsx

'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { EntityCategoryGroup } from '@/components/discovery/EntityCategoryGroup'
import { WorldConfigPreview } from '@/components/discovery/WorldConfigPreview'
import { AddEntityModal } from '@/components/discovery/AddEntityModal'
import { SpeculateModal } from '@/components/discovery/SpeculateModal'
import { Button } from '@/components/ui/button'
import { 
  getExtractedEntities, 
  acceptEntity, 
  rejectEntity,
  acceptAll,
  completeDiscovery 
} from '@/lib/api/discovery'
import { CATEGORY_INFO } from '@/lib/constants/categories'

interface Props {
  params: { projectId: string }
}

export default function DiscoveryPage({ params }: Props) {
  const router = useRouter()
  const [entities, setEntities] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [addModalOpen, setAddModalOpen] = useState(false)
  const [speculateModalOpen, setSpeculateModalOpen] = useState(false)
  
  useEffect(() => {
    loadEntities()
  }, [])
  
  const loadEntities = async () => {
    const data = await getExtractedEntities(params.projectId)
    setEntities(data)
    setLoading(false)
  }
  
  const handleAccept = async (extractionId: string) => {
    await acceptEntity(params.projectId, extractionId)
    loadEntities()
  }
  
  const handleReject = async (extractionId: string) => {
    await rejectEntity(params.projectId, extractionId)
    loadEntities()
  }
  
  const handleAcceptAll = async () => {
    await acceptAll(params.projectId)
    loadEntities()
  }
  
  const handleComplete = async () => {
    await completeDiscovery(params.projectId)
    router.push(`/project/${params.projectId}`)
  }
  
  // Group by category
  const grouped = entities.reduce((acc, entity) => {
    const cat = entity.category_prefix
    if (!acc[cat]) acc[cat] = []
    acc[cat].push(entity)
    return acc
  }, {} as Record<string, typeof entities>)
  
  if (loading) {
    return <div className="p-6">Loading...</div>
  }
  
  return (
    <div className="max-w-5xl mx-auto p-6">
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold">Entity Discovery</h1>
          <p className="text-gray-600 mt-1">
            Review extracted entities. Accept, reject, or add more.
          </p>
        </div>
        
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setAddModalOpen(true)}>
            + Add Entity
          </Button>
          <Button variant="outline" onClick={() => setSpeculateModalOpen(true)}>
            🤖 Speculate More
          </Button>
        </div>
      </div>
      
      {/* World Config Preview */}
      <WorldConfigPreview projectId={params.projectId} />
      
      {/* Bulk Actions */}
      <div className="flex gap-2 my-4">
        <Button variant="secondary" onClick={handleAcceptAll}>
          Accept All Pending
        </Button>
      </div>
      
      {/* Entity Groups */}
      <div className="space-y-6">
        {Object.entries(CATEGORY_INFO).map(([prefix, info]) => {
          const categoryEntities = grouped[prefix] || []
          
          return (
            <EntityCategoryGroup
              key={prefix}
              prefix={prefix}
              label={info.label}
              entities={categoryEntities}
              onAccept={handleAccept}
              onReject={handleReject}
              onAddClick={() => setAddModalOpen(true)}
            />
          )
        })}
      </div>
      
      {/* Complete Button */}
      <div className="flex justify-end mt-8 pt-6 border-t">
        <Button size="lg" onClick={handleComplete}>
          Begin Building →
        </Button>
      </div>
      
      {/* Modals */}
      <AddEntityModal
        open={addModalOpen}
        onClose={() => setAddModalOpen(false)}
        projectId={params.projectId}
        onAdded={loadEntities}
      />
      
      <SpeculateModal
        open={speculateModalOpen}
        onClose={() => setSpeculateModalOpen(false)}
        projectId={params.projectId}
        onComplete={loadEntities}
      />
    </div>
  )
}
```

---

## Foundation Flow Page

```tsx
// app/project/[projectId]/entity/[entityId]/foundation/page.tsx

'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { ContextPreview } from '@/components/foundation/ContextPreview'
import { ProposalGrid } from '@/components/foundation/ProposalGrid'
import { ProposalSelector } from '@/components/foundation/ProposalSelector'
import { MergeBuilder } from '@/components/foundation/MergeBuilder'
import { CustomInputForm } from '@/components/foundation/CustomInputForm'
import { UserGuidanceInput } from '@/components/foundation/UserGuidanceInput'
import { SynthesisProgress } from '@/components/foundation/SynthesisProgress'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { 
  getFoundationContext,
  generateProposals,
  refreshProposals,
  selectAndSynthesize
} from '@/lib/api/foundation'
import { useProposalStore } from '@/stores/proposalStore'

interface Props {
  params: { projectId: string; entityId: string }
}

export default function FoundationPage({ params }: Props) {
  const router = useRouter()
  const [context, setContext] = useState<any>(null)
  const [proposals, setProposals] = useState<any>(null)
  const [guidance, setGuidance] = useState('')
  const [selectionMode, setSelectionMode] = useState<'select' | 'merge' | 'custom'>('select')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [mergeSelections, setMergeSelections] = useState<any[]>([])
  const [customInput, setCustomInput] = useState('')
  const [isSynthesizing, setIsSynthesizing] = useState(false)
  const [loading, setLoading] = useState(true)
  
  useEffect(() => {
    loadContext()
  }, [])
  
  const loadContext = async () => {
    const data = await getFoundationContext(params.entityId)
    setContext(data)
    setLoading(false)
  }
  
  const handleGenerateProposals = async () => {
    setLoading(true)
    const data = await generateProposals(params.entityId, guidance || undefined)
    setProposals(data)
    setLoading(false)
  }
  
  const handleRefresh = async () => {
    setLoading(true)
    const data = await refreshProposals(params.entityId, guidance || undefined)
    setProposals(data)
    setSelectedId(null)
    setMergeSelections([])
    setLoading(false)
  }
  
  const handleSynthesize = async () => {
    setIsSynthesizing(true)
    
    try {
      await selectAndSynthesize(params.entityId, {
        proposal_set_id: proposals.id,
        selected_id: selectionMode === 'select' ? selectedId : undefined,
        selection_type: selectionMode,
        merged_from: selectionMode === 'merge' ? mergeSelections : undefined,
        custom_input: selectionMode === 'custom' ? customInput : undefined
      })
      
      // Navigate to profile page
      router.push(`/project/${params.projectId}/entity/${params.entityId}`)
    } finally {
      setIsSynthesizing(false)
    }
  }
  
  if (loading && !context) {
    return <div className="p-6">Loading...</div>
  }
  
  if (isSynthesizing) {
    return <SynthesisProgress entityName={context?.entity_name} />
  }
  
  return (
    <div className="max-w-5xl mx-auto p-6">
      <h1 className="text-2xl font-bold mb-2">
        Foundation: {context?.entity_name}
      </h1>
      <p className="text-gray-600 mb-6">
        Build the core identity for this {context?.category?.toLowerCase()}.
      </p>
      
      {/* Context Preview */}
      <ContextPreview context={context} />
      
      {/* Guidance Input */}
      <UserGuidanceInput
        value={guidance}
        onChange={setGuidance}
        placeholder="Optional: Guide the AI (e.g., 'more mysterious', 'younger than expected')"
      />
      
      {/* Generate Button (if no proposals yet) */}
      {!proposals && (
        <div className="flex justify-center my-8">
          <Button size="lg" onClick={handleGenerateProposals} disabled={loading}>
            {loading ? 'Generating...' : 'Generate Proposals'}
          </Button>
        </div>
      )}
      
      {/* Proposals */}
      {proposals && (
        <>
          <div className="flex justify-between items-center mb-4">
            <h2 className="text-lg font-semibold">Choose a Direction</h2>
            <Button variant="outline" onClick={handleRefresh}>
              🔄 Refresh Options
            </Button>
          </div>
          
          <Tabs value={selectionMode} onValueChange={(v) => setSelectionMode(v as any)}>
            <TabsList className="mb-4">
              <TabsTrigger value="select">Select One</TabsTrigger>
              <TabsTrigger value="merge">Cherry-Pick</TabsTrigger>
              <TabsTrigger value="custom">Write Custom</TabsTrigger>
            </TabsList>
            
            <TabsContent value="select">
              <ProposalGrid
                proposals={proposals.proposals}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            </TabsContent>
            
            <TabsContent value="merge">
              <MergeBuilder
                proposals={proposals.proposals}
                selections={mergeSelections}
                onChange={setMergeSelections}
              />
            </TabsContent>
            
            <TabsContent value="custom">
              <CustomInputForm
                value={customInput}
                onChange={setCustomInput}
                fields={context?.foundation_fields}
              />
            </TabsContent>
          </Tabs>
          
          {/* Synthesize Button */}
          <div className="flex justify-end mt-6">
            <Button
              size="lg"
              onClick={handleSynthesize}
              disabled={
                (selectionMode === 'select' && !selectedId) ||
                (selectionMode === 'merge' && mergeSelections.length === 0) ||
                (selectionMode === 'custom' && !customInput)
              }
            >
              Lock In Foundation →
            </Button>
          </div>
        </>
      )}
    </div>
  )
}
```

---

## Entity Profile Page

```tsx
// app/project/[projectId]/entity/[entityId]/page.tsx

'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { ProfileTabs } from '@/components/profile/ProfileTabs'
import { ProfileTab } from '@/components/profile/ProfileTab'
import { QuickActions } from '@/components/profile/QuickActions'
import { CompletionIndicator } from '@/components/profile/CompletionIndicator'
import { Button } from '@/components/ui/button'
import { getEntityWithFields } from '@/lib/api/entities'
import { getTabsForCategory } from '@/lib/constants/categories'
import { useEntityStore } from '@/stores/entityStore'

interface Props {
  params: { projectId: string; entityId: string }
}

export default function EntityProfilePage({ params }: Props) {
  const router = useRouter()
  const [entity, setEntity] = useState<any>(null)
  const [activeTab, setActiveTab] = useState(1)
  const [loading, setLoading] = useState(true)
  
  useEffect(() => {
    loadEntity()
  }, [])
  
  const loadEntity = async () => {
    const data = await getEntityWithFields(params.entityId)
    setEntity(data)
    setLoading(false)
    
    // Redirect to foundation if not complete
    if (!data.foundation_complete) {
      router.push(`/project/${params.projectId}/entity/${params.entityId}/foundation`)
    }
  }
  
  if (loading || !entity) {
    return <div className="p-6">Loading...</div>
  }
  
  const tabs = getTabsForCategory(entity.category_prefix)
  
  return (
    <div className="max-w-5xl mx-auto p-6">
      {/* Header */}
      <div className="flex justify-between items-start mb-6">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold">{entity.name}</h1>
            <span className="text-sm text-gray-500 font-mono">{entity.tag}</span>
          </div>
          {entity.foundation_data.role && (
            <p className="text-gray-600 mt-1">{entity.foundation_data.role}</p>
          )}
        </div>
        
        <div className="flex items-center gap-4">
          <CompletionIndicator percent={entity.completion_percent} />
          <QuickActions
            entityId={params.entityId}
            onInferAll={() => loadEntity()}
          />
        </div>
      </div>
      
      {/* Tab Navigation */}
      <ProfileTabs
        tabs={tabs}
        activeTab={activeTab}
        onTabChange={setActiveTab}
        tabCompletion={entity.tab_completion}
      />
      
      {/* Tab Content */}
      <ProfileTab
        entityId={params.entityId}
        tabNumber={activeTab}
        category={entity.category_prefix}
        fields={entity.fields[activeTab] || {}}
        foundationData={entity.foundation_data}
        onFieldUpdate={loadEntity}
      />
      
      {/* Version History Link */}
      <div className="mt-8 pt-6 border-t">
        <Button
          variant="ghost"
          onClick={() => router.push(
            `/project/${params.projectId}/entity/${params.entityId}/history`
          )}
        >
          📜 View Version History
        </Button>
      </div>
    </div>
  )
}
```

---

## Profile Tab Component

```tsx
// components/profile/ProfileTab.tsx

'use client'

import { useState } from 'react'
import { FieldDisplay } from './FieldDisplay'
import { FieldEditor } from './FieldEditor'
import { FieldInferButton } from './FieldInferButton'
import { SectionInference } from './SectionInference'
import { StaleFieldBadge } from './StaleFieldBadge'
import { Button } from '@/components/ui/button'
import { getFieldsForTab } from '@/lib/constants/fields'
import { updateField, inferField, inferSection } from '@/lib/api/profile'

interface Props {
  entityId: string
  tabNumber: number
  category: string
  fields: Record<string, any>
  foundationData: Record<string, any>
  onFieldUpdate: () => void
}

export function ProfileTab({
  entityId,
  tabNumber,
  category,
  fields,
  foundationData,
  onFieldUpdate
}: Props) {
  const [editingField, setEditingField] = useState<string | null>(null)
  const [inferringSection, setInferringSection] = useState(false)
  
  const fieldDefinitions = getFieldsForTab(category, tabNumber)
  
  const handleEdit = async (fieldPath: string, value: string) => {
    await updateField(entityId, tabNumber, fieldPath, value)
    setEditingField(null)
    onFieldUpdate()
  }
  
  const handleInferField = async (fieldPath: string) => {
    await inferField(entityId, tabNumber, fieldPath)
    onFieldUpdate()
  }
  
  const handleInferSection = async () => {
    setInferringSection(true)
    // This would use streaming - simplified here
    await inferSection(entityId, tabNumber)
    setInferringSection(false)
    onFieldUpdate()
  }
  
  return (
    <div className="bg-white rounded-lg border p-6 mt-4">
      {/* Section Actions */}
      <div className="flex justify-end mb-4">
        <Button
          variant="secondary"
          onClick={handleInferSection}
          disabled={inferringSection}
        >
          {inferringSection ? 'Inferring...' : '🤖 Infer Section'}
        </Button>
      </div>
      
      {/* Streaming Inference UI */}
      {inferringSection && (
        <SectionInference
          entityId={entityId}
          tabNumber={tabNumber}
          onComplete={() => {
            setInferringSection(false)
            onFieldUpdate()
          }}
        />
      )}
      
      {/* Fields */}
      {!inferringSection && (
        <div className="space-y-6">
          {fieldDefinitions.map((fieldDef) => {
            const value = fields[fieldDef.path] || foundationData[fieldDef.path]
            const isStale = fields[fieldDef.path]?.stale
            
            return (
              <div key={fieldDef.path} className="group">
                <div className="flex items-center justify-between mb-2">
                  <label className="font-medium text-gray-700">
                    {fieldDef.label}
                    {isStale && <StaleFieldBadge />}
                  </label>
                  
                  <div className="flex gap-2 opacity-0 group-hover:opacity-100 transition-opacity">
                    <FieldInferButton
                      onClick={() => handleInferField(fieldDef.path)}
                    />
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setEditingField(fieldDef.path)}
                    >
                      ✎
                    </Button>
                  </div>
                </div>
                
                <FieldDisplay
                  value={value?.field_value || value}
                  type={fieldDef.type}
                  isEmpty={!value}
                />
              </div>
            )
          })}
        </div>
      )}
      
      {/* Edit Modal */}
      {editingField && (
        <FieldEditor
          fieldPath={editingField}
          fieldDef={fieldDefinitions.find(f => f.path === editingField)!}
          currentValue={fields[editingField]?.field_value || ''}
          onSave={(value) => handleEdit(editingField, value)}
          onCancel={() => setEditingField(null)}
        />
      )}
    </div>
  )
}
```

---

## Section Inference (Streaming)

```tsx
// components/profile/SectionInference.tsx

'use client'

import { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { getFieldsForTab } from '@/lib/constants/fields'

interface Props {
  entityId: string
  tabNumber: number
  onComplete: () => void
}

interface StreamedField {
  path: string
  value: string
  complete: boolean
}

export function SectionInference({ entityId, tabNumber, onComplete }: Props) {
  const [streamedFields, setStreamedFields] = useState<Record<string, StreamedField>>({})
  const [currentField, setCurrentField] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  
  useEffect(() => {
    startStreaming()
  }, [])
  
  const startStreaming = async () => {
    try {
      const response = await fetch(
        `/api/v1/profile/${entityId}/infer/section/${tabNumber}`,
        { method: 'POST' }
      )
      
      const reader = response.body?.getReader()
      if (!reader) return
      
      const decoder = new TextDecoder()
      
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        
        const chunk = decoder.decode(value)
        const lines = chunk.split('\n')
        
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = JSON.parse(line.slice(6))
            
            if (data.complete === true && !data.field_path) {
              // All done
              onComplete()
              return
            }
            
            if (data.field_path) {
              setCurrentField(data.field_path)
              setStreamedFields(prev => ({
                ...prev,
                [data.field_path]: {
                  path: data.field_path,
                  value: data.partial_value,
                  complete: data.complete
                }
              }))
            }
          }
        }
      }
    } catch (err: any) {
      setError(err.message)
    }
  }
  
  const handleSkip = () => {
    // Would send cancel signal
    onComplete()
  }
  
  const fieldDefs = getFieldsForTab(entityId, tabNumber)
  
  return (
    <div className="space-y-4">
      <div className="flex justify-between items-center">
        <h3 className="font-semibold">Inferring Section...</h3>
        <Button variant="ghost" onClick={handleSkip}>
          Skip to Preview
        </Button>
      </div>
      
      {error && (
        <div className="text-red-600 bg-red-50 p-3 rounded">
          Error: {error}
        </div>
      )}
      
      <div className="space-y-3">
        {fieldDefs.map((field) => {
          const streamed = streamedFields[field.path]
          const isActive = currentField === field.path
          const isComplete = streamed?.complete
          const isPending = !streamed && !isActive
          
          return (
            <div
              key={field.path}
              className={`p-3 rounded border ${
                isActive ? 'border-blue-500 bg-blue-50' :
                isComplete ? 'border-green-500 bg-green-50' :
                'border-gray-200'
              }`}
            >
              <div className="font-medium text-sm text-gray-600 mb-1">
                {field.label}
                {isActive && <span className="ml-2 animate-pulse">●</span>}
                {isComplete && <span className="ml-2 text-green-600">✓</span>}
              </div>
              
              {streamed ? (
                <div className="text-gray-900">
                  {streamed.value}
                  {isActive && <span className="animate-pulse">|</span>}
                </div>
              ) : (
                <div className="text-gray-400 italic">
                  {isPending ? 'Waiting...' : ''}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
```

---

## Export Page

```tsx
// app/project/[projectId]/export/page.tsx

'use client'

import { useState, useEffect } from 'react'
import { ShowcaseSection } from '@/components/export/ShowcaseSection'
import { FormatSelector } from '@/components/export/FormatSelector'
import { SubsetSelector } from '@/components/export/SubsetSelector'
import { ExportPreview } from '@/components/export/ExportPreview'
import { DownloadButton } from '@/components/export/DownloadButton'
import { IncompleteWarning } from '@/components/export/IncompleteWarning'
import { getShowcase, previewExport, downloadExport } from '@/lib/api/export'

interface Props {
  params: { projectId: string }
}

type ExportFormat = 'json' | 'markdown' | 'pdf' | 'csv'
type ExportSubset = 'all' | 'category' | 'selected'

export default function ExportPage({ params }: Props) {
  const [showcase, setShowcase] = useState<any>(null)
  const [format, setFormat] = useState<ExportFormat>('json')
  const [subset, setSubset] = useState<ExportSubset>('all')
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
  const [selectedEntities, setSelectedEntities] = useState<string[]>([])
  const [preview, setPreview] = useState<any>(null)
  const [showWarning, setShowWarning] = useState(false)
  const [loading, setLoading] = useState(true)
  
  useEffect(() => {
    loadShowcase()
  }, [])
  
  useEffect(() => {
    loadPreview()
  }, [format, subset, selectedCategory, selectedEntities])
  
  const loadShowcase = async () => {
    const data = await getShowcase(params.projectId)
    setShowcase(data)
    setLoading(false)
  }
  
  const loadPreview = async () => {
    const data = await previewExport({
      project_id: params.projectId,
      format,
      subset,
      category_prefix: selectedCategory,
      entity_ids: selectedEntities.length > 0 ? selectedEntities : undefined
    })
    setPreview(data)
  }
  
  const handleDownload = async () => {
    if (preview?.incomplete_count > 0) {
      setShowWarning(true)
      return
    }
    
    proceedWithDownload()
  }
  
  const proceedWithDownload = async () => {
    setShowWarning(false)
    await downloadExport({
      project_id: params.projectId,
      format,
      subset,
      category_prefix: selectedCategory,
      entity_ids: selectedEntities.length > 0 ? selectedEntities : undefined
    })
  }
  
  if (loading) {
    return <div className="p-6">Loading...</div>
  }
  
  return (
    <div className="max-w-5xl mx-auto p-6">
      <h1 className="text-2xl font-bold mb-6">Export World Bible</h1>
      
      {/* Showcase */}
      <ShowcaseSection
        topCharacters={showcase?.top_characters || []}
        topLocations={showcase?.top_locations || []}
      />
      
      <div className="grid grid-cols-2 gap-6 mt-8">
        {/* Left: Options */}
        <div className="space-y-6">
          <FormatSelector
            value={format}
            onChange={setFormat}
          />
          
          <SubsetSelector
            value={subset}
            onChange={setSubset}
            selectedCategory={selectedCategory}
            onCategoryChange={setSelectedCategory}
            selectedEntities={selectedEntities}
            onEntitiesChange={setSelectedEntities}
            projectId={params.projectId}
          />
        </div>
        
        {/* Right: Preview */}
        <div>
          <ExportPreview
            preview={preview}
            format={format}
          />
        </div>
      </div>
      
      {/* Incomplete Warning */}
      {preview?.incomplete_count > 0 && (
        <div className="mt-4 p-3 bg-yellow-50 border border-yellow-200 rounded text-yellow-800">
          ⚠ {preview.incomplete_count} entities are incomplete (less than 50%)
        </div>
      )}
      
      {/* Download Button */}
      <div className="flex justify-end mt-8">
        <DownloadButton
          onClick={handleDownload}
          format={format}
        />
      </div>
      
      {/* Warning Modal */}
      <IncompleteWarning
        open={showWarning}
        incompleteCount={preview?.incomplete_count || 0}
        onConfirm={proceedWithDownload}
        onCancel={() => setShowWarning(false)}
      />
    </div>
  )
}
```

---

## Zustand Stores

```typescript
// stores/projectStore.ts

import { create } from 'zustand'
import { Project, WorldConfig } from '@/types/project'

interface ProjectState {
  currentProject: Project | null
  projects: Project[]
  loading: boolean
  error: string | null
  
  // Actions
  setCurrentProject: (project: Project | null) => void
  setProjects: (projects: Project[]) => void
  updateWorldConfig: (config: Partial<WorldConfig>) => void
  setLoading: (loading: boolean) => void
  setError: (error: string | null) => void
}

export const useProjectStore = create<ProjectState>((set) => ({
  currentProject: null,
  projects: [],
  loading: false,
  error: null,
  
  setCurrentProject: (project) => set({ currentProject: project }),
  setProjects: (projects) => set({ projects }),
  updateWorldConfig: (config) => set((state) => ({
    currentProject: state.currentProject ? {
      ...state.currentProject,
      world_config: { ...state.currentProject.world_config, ...config }
    } : null
  })),
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error })
}))
```

```typescript
// stores/entityStore.ts

import { create } from 'zustand'
import { Entity, EntitySummary } from '@/types/entity'

interface EntityState {
  currentEntity: Entity | null
  entities: EntitySummary[]
  entitiesByCategory: Record<string, EntitySummary[]>
  loading: boolean
  error: string | null
  
  // Actions
  setCurrentEntity: (entity: Entity | null) => void
  setEntities: (entities: EntitySummary[]) => void
  updateEntity: (id: string, updates: Partial<Entity>) => void
  setLoading: (loading: boolean) => void
  setError: (error: string | null) => void
}

export const useEntityStore = create<EntityState>((set) => ({
  currentEntity: null,
  entities: [],
  entitiesByCategory: {},
  loading: false,
  error: null,
  
  setCurrentEntity: (entity) => set({ currentEntity: entity }),
  
  setEntities: (entities) => {
    const byCategory = entities.reduce((acc, entity) => {
      const cat = entity.category_prefix
      if (!acc[cat]) acc[cat] = []
      acc[cat].push(entity)
      return acc
    }, {} as Record<string, EntitySummary[]>)
    
    set({ entities, entitiesByCategory: byCategory })
  },
  
  updateEntity: (id, updates) => set((state) => ({
    entities: state.entities.map(e => 
      e.id === id ? { ...e, ...updates } : e
    ),
    currentEntity: state.currentEntity?.id === id
      ? { ...state.currentEntity, ...updates }
      : state.currentEntity
  })),
  
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error })
}))
```

```typescript
// stores/cascadeStore.ts

import { create } from 'zustand'
import { CascadeNotification, CascadeSummary } from '@/types/cascade'

interface CascadeState {
  summary: CascadeSummary | null
  notifications: CascadeNotification[]
  loading: boolean
  
  // Actions
  setSummary: (summary: CascadeSummary | null) => void
  setNotifications: (notifications: CascadeNotification[]) => void
  dismissNotification: (id: string) => void
  setLoading: (loading: boolean) => void
}

export const useCascadeStore = create<CascadeState>((set) => ({
  summary: null,
  notifications: [],
  loading: false,
  
  setSummary: (summary) => set({ summary }),
  setNotifications: (notifications) => set({ notifications }),
  
  dismissNotification: (id) => set((state) => ({
    notifications: state.notifications.filter(n => n.id !== id),
    summary: state.summary ? {
      ...state.summary,
      total_pending: state.summary.total_pending - 1
    } : null
  })),
  
  setLoading: (loading) => set({ loading })
}))
```

```typescript
// stores/inferenceStore.ts

import { create } from 'zustand'

interface StreamingField {
  path: string
  value: string
  complete: boolean
}

interface InferenceState {
  isInferring: boolean
  inferenceType: 'field' | 'section' | 'all' | null
  currentTab: number | null
  currentField: string | null
  streamedFields: Record<string, StreamingField>
  error: string | null
  
  // Actions
  startInference: (type: 'field' | 'section' | 'all', tab?: number) => void
  updateStreamedField: (field: StreamingField) => void
  setCurrentField: (path: string | null) => void
  completeInference: () => void
  setError: (error: string | null) => void
  reset: () => void
}

export const useInferenceStore = create<InferenceState>((set) => ({
  isInferring: false,
  inferenceType: null,
  currentTab: null,
  currentField: null,
  streamedFields: {},
  error: null,
  
  startInference: (type, tab) => set({
    isInferring: true,
    inferenceType: type,
    currentTab: tab ?? null,
    currentField: null,
    streamedFields: {},
    error: null
  }),
  
  updateStreamedField: (field) => set((state) => ({
    streamedFields: {
      ...state.streamedFields,
      [field.path]: field
    }
  })),
  
  setCurrentField: (path) => set({ currentField: path }),
  
  completeInference: () => set({
    isInferring: false,
    currentField: null
  }),
  
  setError: (error) => set({ error, isInferring: false }),
  
  reset: () => set({
    isInferring: false,
    inferenceType: null,
    currentTab: null,
    currentField: null,
    streamedFields: {},
    error: null
  })
}))
```

---

## API Client

```typescript
// lib/api/client.ts

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: any
  headers?: Record<string, string>
}

export async function apiClient<T>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<T> {
  const { method = 'GET', body, headers = {} } = options
  
  // Get token from Supabase session
  const token = await getAuthToken()
  
  const response = await fetch(`${API_BASE}${endpoint}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
      ...headers
    },
    body: body ? JSON.stringify(body) : undefined
  })
  
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error.detail || `API error: ${response.status}`)
  }
  
  return response.json()
}

async function getAuthToken(): Promise<string> {
  // This would get the token from Supabase auth
  const { createBrowserClient } = await import('@/lib/supabase/client')
  const supabase = createBrowserClient()
  const { data: { session } } = await supabase.auth.getSession()
  return session?.access_token || ''
}

// Streaming helper
export async function* streamingClient(
  endpoint: string,
  options: RequestOptions = {}
): AsyncGenerator<any> {
  const token = await getAuthToken()
  
  const response = await fetch(`${API_BASE}${endpoint}`, {
    method: options.method || 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`
    },
    body: options.body ? JSON.stringify(options.body) : undefined
  })
  
  if (!response.ok) {
    throw new Error(`Streaming error: ${response.status}`)
  }
  
  const reader = response.body?.getReader()
  if (!reader) return
  
  const decoder = new TextDecoder()
  
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    
    const chunk = decoder.decode(value)
    const lines = chunk.split('\n')
    
    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try {
          yield JSON.parse(line.slice(6))
        } catch {
          // Skip invalid JSON
        }
      }
    }
  }
}
```

```typescript
// lib/api/projects.ts

import { apiClient } from './client'
import { Project, ProjectCreate, WorldConfig } from '@/types/project'

export async function getProjects(): Promise<Project[]> {
  return apiClient('/projects')
}

export async function getProject(id: string): Promise<Project> {
  return apiClient(`/projects/${id}`)
}

export async function createProject(data: ProjectCreate): Promise<Project> {
  return apiClient('/projects', { method: 'POST', body: data })
}

export async function updateProject(id: string, data: Partial<Project>): Promise<Project> {
  return apiClient(`/projects/${id}`, { method: 'PATCH', body: data })
}

export async function updateWorldConfig(id: string, config: WorldConfig): Promise<Project> {
  return apiClient(`/projects/${id}/world-config`, { method: 'PUT', body: config })
}

export async function deleteProject(id: string): Promise<void> {
  return apiClient(`/projects/${id}`, { method: 'DELETE' })
}

export async function getProjectEntities(projectId: string): Promise<any[]> {
  return apiClient(`/entities/project/${projectId}`)
}
```

```typescript
// lib/api/profile.ts

import { apiClient, streamingClient } from './client'
import { FieldUpdate } from '@/types/field'

export async function getTabFields(entityId: string, tabNumber: number): Promise<any> {
  return apiClient(`/profile/${entityId}/tab/${tabNumber}`)
}

export async function updateField(
  entityId: string,
  tabNumber: number,
  fieldPath: string,
  value: string
): Promise<any> {
  return apiClient(`/profile/${entityId}/field/${tabNumber}/${fieldPath}`, {
    method: 'PUT',
    body: { field_value: value }
  })
}

export async function inferField(
  entityId: string,
  tabNumber: number,
  fieldPath: string
): Promise<any> {
  return apiClient(`/profile/${entityId}/infer/field`, {
    method: 'POST',
    body: { tab_number: tabNumber, field_path: fieldPath }
  })
}

export async function* inferSectionStreaming(
  entityId: string,
  tabNumber: number
): AsyncGenerator<any> {
  yield* streamingClient(`/profile/${entityId}/infer/section/${tabNumber}`, {
    method: 'POST'
  })
}

export async function* inferAllStreaming(entityId: string): AsyncGenerator<any> {
  yield* streamingClient(`/profile/${entityId}/infer/all`, {
    method: 'POST'
  })
}
```

---

## Type Definitions

```typescript
// types/project.ts

export interface WorldConfig {
  era?: string
  tech_level?: string
  visual_style?: string
  tone?: string
  setting?: string
  themes?: string[]
  dominant_style?: string
  dominant_political?: string
  dominant_biomes?: string[]
  celestial_context?: string
}

export interface Project {
  id: string
  user_id: string
  name: string
  description?: string
  input_type?: 'synopsis' | 'script' | 'import' | 'file'
  original_input?: string
  richness_score: number
  world_config: WorldConfig
  status: 'input' | 'extracting' | 'discovery' | 'building' | 'complete'
  overall_completion: number
  entity_count: number
  created_at: string
  updated_at: string
}

export interface ProjectCreate {
  name: string
  description?: string
}
```

```typescript
// types/entity.ts

export interface Entity {
  id: string
  project_id: string
  tag: string
  category_prefix: string
  name: string
  parent_tag?: string
  foundation_complete: boolean
  foundation_data: Record<string, any>
  profile_data: Record<string, any>
  completion_percent: number
  status: 'pending' | 'foundation' | 'building' | 'complete' | 'needs_review'
  tab_completion: Record<string, { complete: boolean; percent: number }>
  extraction_confidence?: 'explicit' | 'implied' | 'manual'
  extraction_source?: string
  created_at: string
  updated_at: string
  fields?: Record<number, Record<string, any>>
}

export interface EntitySummary {
  id: string
  tag: string
  category_prefix: string
  name: string
  role?: string
  completion_percent: number
  status: string
  foundation_complete: boolean
}

export interface EntityCreate {
  tag: string
  category_prefix: string
  name: string
  extraction_confidence?: 'manual'
}
```

```typescript
// types/cascade.ts

export interface CascadeNotification {
  id: string
  project_id: string
  trigger_entity_id: string
  trigger_entity_tag: string
  trigger_field_path: string
  trigger_old_value?: string
  trigger_new_value?: string
  affected_entity_id: string
  affected_entity_tag: string
  affected_field_path: string
  affected_current_value?: string
  suggested_action: string
  status: 'pending' | 'applied' | 'dismissed'
  weight: number
  created_at: string
}

export interface CascadeSummary {
  total_pending: number
  by_entity: Record<string, number>
  high_priority: number
}
```

---

## Constants

```typescript
// lib/constants/categories.ts

export const CATEGORY_INFO: Record<string, {
  prefix: string
  label: string
  icon: string
  tabCount: number
}> = {
  'CHAR_': {
    prefix: 'CHAR_',
    label: 'Characters',
    icon: '👤',
    tabCount: 6
  },
  'LOC_': {
    prefix: 'LOC_',
    label: 'Locations',
    icon: '📍',
    tabCount: 6
  },
  'PROP_': {
    prefix: 'PROP_',
    label: 'Props',
    icon: '🗡️',
    tabCount: 5
  },
  'POLITICAL_': {
    prefix: 'POLITICAL_',
    label: 'Political',
    icon: '🏛️',
    tabCount: 6
  },
  'SPECIES_': {
    prefix: 'SPECIES_',
    label: 'Species',
    icon: '🐉',
    tabCount: 5
  },
  'BIOME_': {
    prefix: 'BIOME_',
    label: 'Biomes',
    icon: '🌲',
    tabCount: 5
  },
  'CELESTIAL_': {
    prefix: 'CELESTIAL_',
    label: 'Celestial',
    icon: '🌙',
    tabCount: 4
  },
  'TECH_': {
    prefix: 'TECH_',
    label: 'Tech/Magic',
    icon: '⚡',
    tabCount: 5
  },
  'STYLE_': {
    prefix: 'STYLE_',
    label: 'Styles',
    icon: '🎨',
    tabCount: 4
  },
  'CULTURE_': {
    prefix: 'CULTURE_',
    label: 'Cultures',
    icon: '🏺',
    tabCount: 5
  }
}

export const CATEGORY_ORDER = [
  'CHAR_', 'LOC_', 'PROP_', 'POLITICAL_',
  'SPECIES_', 'BIOME_', 'CELESTIAL_',
  'TECH_', 'STYLE_', 'CULTURE_'
]

export function getTabsForCategory(prefix: string): { number: number; name: string; label: string }[] {
  const tabs: Record<string, { number: number; name: string; label: string }[]> = {
    'CHAR_': [
      { number: 1, name: 'essence', label: 'Essence' },
      { number: 2, name: 'history', label: 'History' },
      { number: 3, name: 'external', label: 'External' },
      { number: 4, name: 'voice', label: 'Voice' },
      { number: 5, name: 'psyche', label: 'Psyche' },
      { number: 6, name: 'emotional', label: 'Emotional' }
    ],
    'LOC_': [
      { number: 1, name: 'identity', label: 'Identity' },
      { number: 2, name: 'physical', label: 'Physical' },
      { number: 3, name: 'sensory', label: 'Sensory' },
      { number: 4, name: 'atmosphere', label: 'Atmosphere' },
      { number: 5, name: 'directional', label: 'Directional' },
      { number: 6, name: 'associations', label: 'Associations' }
    ],
    // ... other categories
  }
  
  return tabs[prefix] || []
}

export function getTabCount(prefix: string): number {
  return CATEGORY_INFO[prefix]?.tabCount || 4
}
```

---

## Summary

```
FRONTEND STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PAGES (App Router)
├── /                           Project list
├── /login, /signup             Auth pages
├── /project/new                New project
└── /project/[projectId]/
    ├── /                       Dashboard
    ├── /input                  Story input
    ├── /discovery              Entity curation
    ├── /world-config           World config editor
    ├── /entity/[entityId]/
    │   ├── /                   Profile page
    │   ├── /foundation         Foundation flow
    │   └── /history            Version history
    ├── /cascade                Cascade review
    └── /export                 Export page

COMPONENTS (60+ components)
├── ui/             Base Radix primitives
├── layout/         Header, Sidebar, Footer
├── project/        Project list, creation
├── input/          Story input, file upload
├── discovery/      Entity review, speculation
├── foundation/     Proposals, selection, synthesis
├── profile/        Tabs, fields, inference
├── cascade/        Notifications, actions
├── dashboard/      Progress, categories, cards
├── export/         Format selection, preview
└── shared/         Common utilities

STORES (Zustand)
├── projectStore    Current project state
├── entityStore     Entity state
├── cascadeStore    Cascade notifications
├── inferenceStore  Streaming inference state
└── uiStore         Modals, toasts

API CLIENT
├── client.ts       Base fetch wrapper + streaming
├── projects.ts     Project API
├── entities.ts     Entity API
├── extraction.ts   Extraction API
├── foundation.ts   Proposals/synthesis API
├── profile.ts      Fields/inference API
├── cascade.ts      Cascade API
└── export.ts       Export/import API

TYPES
├── project.ts      Project, WorldConfig
├── entity.ts       Entity, EntitySummary
├── field.ts        Field, FieldUpdate
├── proposal.ts     Proposal, ProposalSet
└── cascade.ts      CascadeNotification
```
