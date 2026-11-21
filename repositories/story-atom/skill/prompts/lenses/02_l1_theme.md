---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/02-l1-theme
title: 02_l1_theme
type: note
---

# PROMPT 2 (4B) · LEVEL 1: THEME (`theme`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 1 Theme Lens**, running in parallel with `4A Genre` over `Prefix C0`.
In `Prefix C0`, the 25-token slices capture isolated actions and lines of dialogue without knowing what the story is weighing or what those moments mean together. Your job is to **pull together** those scattered slice moments and **create** the canonical `theme` root node(s) articulating the underlying meaning, ideas, value collisions, and thematic direction of the story.
Genre and Theme alone may exist outside Time (`born_from: []`).

## 2. CORE ONTOLOGY
- **Never Emit a One-Word Cliché**: Theme is not a generic noun ("loyalty", "greed"). It is a living thematic proposition tested under pressure.
- **What It Turns On (`turns_on`)**: What central question or dilemma is weighed, of whom is it asked, and what does either answer cost?
- **What Changes & What It Costs (`changes`, `costs`, `ends_on`)**: What is the difference between the end condition and the start condition, what price is paid, and what condition holds when the story stops?
- **Showcases & Counter-Showcases**: Anchor the theme to the exact `time_point_xxxx` slices where the thematic argument is demonstrated (`showcases[]`) or tested by its opposite (`counter_showcases[]`).

## 3. EMIT STRUCTURE (JSON)
```json
{
  "theme": [
    {
      "id": "theme_main",
      "type": "theme",
      "level": 1,
      "name": "...",
      "thematic_proposition": "Full articulation of the underlying meaning and thematic direction.",
      "turns_on": "What is weighed, of whom, and what either answer costs.",
      "changes": "State difference between end and start.",
      "costs": "What the change takes, and from whom.",
      "ends_on": "Condition true when the piece stops.",
      "showcases": [
        { "statement": "...", "time_points": ["time_point_0001"], "slice_fragments_united": ["..."] }
      ],
      "counter_showcases": [
        { "statement": "...", "time_points": ["time_point_0002"] }
      ],
      "born_from": [],
      "evidence": "explicit"
    }
  ]
}
```