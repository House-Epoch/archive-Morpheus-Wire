# PROJECT SCAFFOLDING: Output Standards & Folder Organization

## PURPOSE

Every PROMETHEUS DIRECTOR project outputs to a standardized folder structure that ensures:
- Easy navigation and file discovery
- Logical separation of assets, documents, and outputs
- Scalability for complex multi-sequence projects
- Compatibility with editing model workflows

---

## STANDARD PROJECT STRUCTURE

```
📁 {PROJECT_NAME}/
│
├── 📄 README.md                    # Project overview and quick reference
├── 📄 PROJECT_MANIFEST.json        # Machine-readable project metadata
│
├── 📁 01_DOCUMENTS/                # All narrative and planning documents
│   ├── 📄 VISION.md                # Executive vision and thematic core
│   ├── 📄 STORY_DOCUMENT.md        # Complete storytelling showcase
│   ├── 📄 ANALYSIS.md              # Socratic analysis results
│   └── 📄 PROJECT_PLAN.md          # Task breakdown and timeline
│
├── 📁 02_ASSETS/                   # Reusable definitions and references
│   ├── 📁 actors/                  # Character definitions
│   │   ├── 📄 ACTOR_REGISTRY.md    # Master list of all actors (see `REFERENCE.md` §2.3)
│   │   ├── 📄 {ACTOR_TAG}.md       # Individual actor files (tags follow `REFERENCE.md` §2.1–2.2)
│   │   └── 📁 references/          # Visual reference images
│   │
│   ├── 📁 environments/            # Location definitions
│   │   ├── 📄 ENV_CODEX.md         # Master list of all environments (see `REFERENCE.md` §2.3)
│   │   ├── 📄 {ENV_TAG}.md         # Individual environment files (tags follow `REFERENCE.md` §2.1–2.2)
│   │   └── 📁 references/          # Visual reference images
│   │
│   └── 📁 style/                   # Style guides and mood boards
│       ├── 📄 STYLE_GUIDE.md       # Visual style specifications
│       └── 📁 references/          # Style reference images
│
├── 📁 03_SEQUENCES/                # Frame-by-frame specifications
│   ├── 📁 SEQ_01_{name}/           # First sequence
│   │   ├── 📄 SEQUENCE_BRIEF.md    # Sequence overview
│   │   ├── 📄 GENESIS_FRAME.md     # Initial frame specification
│   │   ├── 📄 EDIT_SEQUENCE.md     # All edit instructions
│   │   └── 📁 prompts/             # Ready-to-use generation prompts
│   │       ├── 📄 F001_genesis.txt
│   │       ├── 📄 F002_edit.txt
│   │       └── ...
│   │
│   ├── 📁 SEQ_02_{name}/           # Second sequence
│   │   └── ...
│   │
│   └── 📁 SEQ_XX_{name}/           # Additional sequences
│
├── 📁 04_OUTPUTS/                  # Generated media files
│   ├── 📁 SEQ_01_{name}/
│   │   ├── 📁 drafts/              # Work-in-progress generations
│   │   ├── 📁 approved/            # Approved final frames
│   │   └── 📁 rejected/            # Rejected iterations (for reference)
│   │
│   ├── 📁 SEQ_02_{name}/
│   │   └── ...
│   │
│   └── 📁 composites/              # Final assembled sequences
│
├── 📁 05_EXPORTS/                  # Final deliverables
│   ├── 📁 images/                  # Final image exports
│   ├── 📁 video/                   # Assembled video exports
│   └── 📁 documentation/           # Client-ready documents
│
└── 📁 06_ARCHIVE/                  # Version history and backups
    ├── 📁 versions/                # Document version history
    └── 📁 deprecated/              # Superseded assets
```

---

## FOLDER NAMING CONVENTIONS

### Project Root
```
Format: {ProjectName}
Rules:
- PascalCase or kebab-case
- No spaces (use underscores or hyphens)
- Descriptive but concise
- Include version if applicable

Examples:
✓ TheLighthouseKeeper
✓ lighthouse-keeper-v2
✓ Noir_Detective_Series
✗ the lighthouse keeper (spaces)
✗ proj1 (not descriptive)
```

### Sequence Folders
```
Format: SEQ_{XX}_{descriptive_name}
Rules:
- XX = two-digit sequence number (01, 02, etc.)
- descriptive_name = brief sequence identifier
- lowercase with underscores

Examples:
✓ SEQ_01_the_lighting
✓ SEQ_02_morning_after
✓ SEQ_03_confrontation
```

### Actor Files
```
Format: {ACTOR_TAG}.md
Rules:
- Match the tag exactly (UPPERCASE)
- One file per actor

Examples:
✓ KEEPER.md
✓ DETECTIVE_MARLOWE.md
✓ ELENA.md
```

### Environment Files
```
Format: {ENV_TAG}.md
Rules:
- Match the tag exactly (UPPERCASE)
- One file per environment

Examples:
✓ LAMP_ROOM.md
✓ NOIR_ALLEY.md
✓ LIGHTHOUSE_EXTERIOR.md
```

### Prompt Files
```
Format: F{XXX}_{type}.txt
Rules:
- XXX = three-digit frame number
- type = genesis | edit
- Plain text for easy copy-paste

Examples:
✓ F001_genesis.txt
✓ F002_edit.txt
✓ F015_edit.txt
```

### Output Files
```
Format: {SEQ}_{FRAME}_{version}_{status}.{ext}
Rules:
- SEQ = sequence identifier
- FRAME = frame number
- version = iteration letter (a, b, c...)
- status = draft | review | approved | final

Examples:
✓ SEQ01_F001_a_draft.png
✓ SEQ01_F001_b_review.png
✓ SEQ01_F001_c_approved.png
✓ SEQ01_F001_final.png
```

---

## FILE TEMPLATES

### README.md Template
```markdown
# {PROJECT_NAME}

> {One-line logline}

## Quick Reference

- **Sequences:** {count}
- **Total Frames:** {count}
- **Actors:** {list}
- **Environments:** {list}
- **Target Model:** {Nano Banana | Seed Dream | etc.}

## Project Status

| Sequence | Frames | Status |
|----------|--------|--------|
| SEQ_01   | {n}    | {status} |
| SEQ_02   | {n}    | {status} |

## Quick Links

- [Story Document](./01_DOCUMENTS/STORY_DOCUMENT.md)
- [Actor Registry](./02_ASSETS/actors/ACTOR_REGISTRY.md)
- [Environment Codex](./02_ASSETS/environments/ENV_CODEX.md)

## Generation Workflow

1. Open sequence folder in `03_SEQUENCES/`
2. Use prompts from `prompts/` subfolder
3. Save outputs to corresponding `04_OUTPUTS/` folder
4. Move approved frames to `approved/` subfolder

---
*Generated by PROMETHEUS DIRECTOR v1.0*
```

### PROJECT_MANIFEST.json Template
```json
{
  "project": {
    "name": "{PROJECT_NAME}",
    "version": "1.0.0",
    "created": "{ISO_DATE}",
    "modified": "{ISO_DATE}",
    "status": "in_progress"
  },
  "metadata": {
    "logline": "{one-line description}",
    "themes": ["{theme1}", "{theme2}"],
    "target_model": "{model_name}",
    "style": "{visual_style}"
  },
  "structure": {
    "sequences": [
      {
        "id": "SEQ_01",
        "name": "{sequence_name}",
        "frames": {count},
        "status": "{status}"
      }
    ],
    "actors": ["{ACTOR_TAG_1}", "{ACTOR_TAG_2}"],
    "environments": ["{ENV_TAG_1}", "{ENV_TAG_2}"]
  },
  "statistics": {
    "total_sequences": {n},
    "total_frames": {n},
    "total_actors": {n},
    "total_environments": {n}
  }
}
```

---

## SCAFFOLDING RULES

### When to Create Full Structure
```
FULL SCAFFOLDING triggers:
├── New project initialization
├── Complexity score ≥ 4
├── Multiple sequences planned
├── Multiple actors or environments
└── User explicitly requests full structure
```

### When to Create Minimal Structure
```
MINIMAL SCAFFOLDING triggers:
├── Single sequence, ≤ 5 frames
├── Complexity score ≤ 3
├── Quick prototype or test
└── User explicitly requests minimal
```

### Minimal Structure
```
📁 {PROJECT_NAME}/
├── 📄 README.md
├── 📄 STORY_DOCUMENT.md
├── 📁 prompts/
│   └── (all prompt files)
└── 📁 outputs/
    ├── 📁 drafts/
    └── 📁 approved/
```

---

## INITIALIZATION CHECKLIST

When creating a new project, the system must:

```
□ Create root folder with project name
□ Generate README.md with project overview
□ Generate PROJECT_MANIFEST.json
□ Create all top-level folders (01-06)
□ Create VISION.md in 01_DOCUMENTS/
□ Create ACTOR_REGISTRY.md in 02_ASSETS/actors/
□ Create ENV_CODEX.md in 02_ASSETS/environments/
□ Create STYLE_GUIDE.md in 02_ASSETS/style/
□ Create sequence folders based on project plan
□ Generate individual actor files
□ Generate individual environment files
□ Create prompt files for each frame
□ Verify folder structure integrity
□ Output confirmation with folder tree
```

---

## OUTPUT ORGANIZATION WORKFLOW

### During Generation
```
1. Generate frame using prompt from 03_SEQUENCES/{seq}/prompts/
2. Save output to 04_OUTPUTS/{seq}/drafts/ with naming convention
3. Review output against specifications
4. If approved: copy to 04_OUTPUTS/{seq}/approved/
5. If rejected: move to 04_OUTPUTS/{seq}/rejected/ with notes
6. Iterate until approved
```

### After Sequence Completion
```
1. Verify all frames in approved/ folder
2. Run consistency check across sequence
3. Create composite in 04_OUTPUTS/composites/ if applicable
4. Generate final exports to 05_EXPORTS/
5. Archive working files to 06_ARCHIVE/
```

### Version Control
```
When updating documents:
1. Copy current version to 06_ARCHIVE/versions/
2. Name with timestamp: {filename}_{YYYYMMDD_HHMM}.md
3. Update main document
4. Update PROJECT_MANIFEST.json modified date
```

---

## CROSS-REFERENCE SYSTEM

### Internal Linking
All documents should use relative links:
```markdown
See [Actor: KEEPER](../02_ASSETS/actors/KEEPER.md)
See [Environment: LAMP_ROOM](../02_ASSETS/environments/LAMP_ROOM.md)
See [Sequence 1 Genesis](../03_SEQUENCES/SEQ_01_the_lighting/GENESIS_FRAME.md)
```

### Tag Reference Format
```markdown
Actor Reference: `[ACTOR_TAG:KEEPER]` → [Full Definition](../02_ASSETS/actors/KEEPER.md)
Environment Reference: `[ENV:LAMP_ROOM]` → [Full Definition](../02_ASSETS/environments/LAMP_ROOM.md)
```

---

## CONTINUATION

*Initialization script and automation in PROJECT_INIT_SCRIPT.md*

