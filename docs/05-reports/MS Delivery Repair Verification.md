---
tags: [type/report, project/morpheus-wire, handoff]
updated: 2026-09-05
---
# MS Delivery Repair Verification

The local draft now authenticates Output downloads through the existing blob API, preserves server filenames (including `.md` scripts), and keeps Studio credentials off external asset hosts. Full-film export rejects any missing required clip with HTTP 409 instead of silently assembling a shorter preview. An explicitly selected partial export still requires every selected clip. Output availability uses the same authored export plan and reports the missing identity; clip counts use logical clip packages rather than frame aliases. Unstamped pod files cannot authorize a Video v2 export.

Native browser verification against the real Supabase-connected local stack opened the existing Brass Key proof project, downloaded its script (1,081 bytes), six-frame storyboard PDF (469,470 bytes, one page/six images), and five-clip ZIP (2,275,496 bytes, valid CRC/order). Final film stayed Pending and named `clip_scene_0001_0006`; an authenticated direct full-film request returned 409 with the same identity. The existing failed video job `437c86ec-b9d3-4360-945c-ff6ee64deb23` was not retried. Project spend remained 91 credits/26 transactions.

Fresh scratch also exposed a Windows long-path read defect: the cloud-hydrated graph existed at a 304-character path but the packaged-graph reader used bare filesystem calls. Reusing `core.windows_path.path_for_io` at graph/map I/O boundaries restored all authored surfaces. A replacement local instance hydrated from Supabase/Storage without copying the first instance's scratch. This proves read hydration, not worker execution resume.

29 focused backend and 31 focused frontend tests passed, plus TypeScript compilation and changed-file ESLint. The Studio design is unchanged. Native downloading demonstrated authenticated runtime requests and real files; external-host credential isolation and refresh/conflict behavior additionally have focused regression tests.

Full correlation table, screenshots, downloaded artifacts and limits: `C:/Users/Nikoles/Dropbox/01-Central-Docs/morpheus-wire/logs/20260905_delivery-repairs/20260905-161900_verify-summary.md`. Project ID: `the_brass_key__full_browser_proof_20260905_1788645570706_38p2xxajb4ye3cjwkbwetygvar`. Example gateway correlations: script `fdce8962538e43e6be7e2846c661f8da`, storyboard `1e205e049cf144f5a48bbee03eb218d7`, clips `a82502eb00bb4534a683616bcfaf0b62`, rejected final `a8f9ec96cd034150ac466d033bdec8c1`.

No deployment, merge, paid generation, full-film quality, audible dialogue, or completed adaptive director-loop proof occurred. The sixth clip and original story omissions still require their owning authoring/integration repairs. The draft base was `1999e9f4`; all observations here use local working changes, not production.
