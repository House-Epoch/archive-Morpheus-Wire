---
aliases: [product, morpheus wire product, what we sell]
tags: [type/concept, project/morpheus-wire]
updated: 2026-09-10
source: docs/00-overview/Product Spec v0.2.1.md · apps/morpheus-studio
---
# Product

Morpheus Wire turns a pitch, source documents and reference images into a
storyboard and finished media: reference plates for cast, locations and props;
composed frames; video clips; comic pages; and export bundles (MP4, PDF, ZIP).
Users pay per unit of media in credits ([[Financial Reconciliation]]).

## Scopes

| Scope | Deliverable | Ladder |
|---|---|---|
| Short film / feature | frames → clips → MP4 | outline → entity → references → script → timeline → video → export |
| Comic | accepted panels → composed pages (PDF / CBZ / ZIP) | outline → entity → references → script → panels → pages → export |
| Trailer | cut selection → frames → clips → MP4 | outline → entity → references → frames → video → export |

Multiple scopes can be active on one project.

## Surfaces

- **Studio** (`app.morpheuswire.io`): project list, onboarding wizard (name,
  scope, pitch, documents, reference images, media style), the workspace with
  tabs Outline · Cast · Props · Locations · Script · Storyboard · Video · Output,
  a timeline, the Morpheus assistant chat, and human gates between stages.
- **Account**: profile, wallet, subscription tier, consent and privacy, legal.
- **Admin console** (staff): metrics, financials, users and grants, posts,
  operator rate table, project debugging.
- **Share links**: read-only observer view of a project.

## The human gates

Each stage ends in a review the user approves before money is spent on the
next: outline → entity (cast/locations/props) → references → script →
timeline → video. Approval is a durable event; the pipeline continues only
after it. Verifiers annotate; they never block.

## What the user must never see

Retry screens for infrastructure reasons, projects stuck "generating" with no
job, paid media that vanished, or a price they were not shown before approval.
Those are the failure classes this redesign retires — see [[Redesign Shape]].

Related: [[Architecture Shape]] · [[Studio Frontend]] · [[Product Spec v0.2.1]]
