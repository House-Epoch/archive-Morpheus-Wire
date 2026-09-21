# Capability evidence

Status as observed on 2026-09-19. Configuration is not proof of a complete workflow.

| Capability | Evidence | Status |
|---|---|---|
| OpenAI text interpretation and strict emit, gpt-5.4 | Real provider responses journaled under operation `35941221-3335-4944-9497-9dd4f16f919b`; interpretation → emit → one repair → dialogue; native browser plus matching SQL records | Execution demonstrated; semantic acceptance failed and correction in progress |
| OpenAI models access | Read-only authenticated model-list request succeeded earlier | Authentication verified only |
| xAI models access | Read-only authenticated model-list request succeeded earlier | Authentication verified only; requested video workflow untested |
| Replicate account access | Read-only authenticated account request succeeded earlier | Authentication verified |
| Replicate `bytedance/seedance-2.0-fast` (owner-chosen synthetic video route, 2026-09-20) | Read-only model + OpenAPI probe (`verification/reviews/seedance-2-0-fast-probe.json`): version `8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158`; inputs `prompt` (required), `image` (first frame), `last_frame_image` (needs `image`), `reference_images` ≤9, `reference_videos` ≤3 / ≤15 s total, `reference_audios` ≤3, `duration` (schema −1..15; **live minimum 4 s**, rejection E006 on prediction `6drqzye97hrmy0d0qxc81j6gcw`), `resolution` 480p/720p, `aspect_ratio` incl. adaptive, `generate_audio`, `seed`; first/last-frame images cannot be combined with reference inputs. Pricing from the public page: $0.07–0.08/s at 480p, $0.15–0.17/s at 720p (video_in tiers are the higher). Live sequential run: prediction `c1svk5a6dnrmr0d0qxfvahqnp8`, 4 s @480p with animatic + 3 plates, output 864×496 h264 + AAC, provider-metered 4 output seconds = **$0.32**, downloaded to `verification/creative-proof/files/seedance-clip-1fcba061-cd66-406a-9ab3-3cd33cec5af4.mp4` | Probe passed; one real clip generated and published awaiting human review; combined animatic + identity references accepted; predecessor chaining implemented but not yet exercised live (needs a second segment) |
| Meshy | Local key configured | Paid modeling/texture/rig workflow untested; Meshy 7 mapping unresolved |
| Stripe | Isolated sandbox-documentation stub and unit checks | Stub only; no real payment or granted credits |
| Audio | Imported-track contract scaffolding; Suno completely removed (no API support; owner confirmed 2026-09-20) | Editor/export not implemented |

The Last Train UI displayed a reported-token cost estimate of approximately $0.2901. This includes the real repair and is not an invoice. Initial invalid output was retained in the private provider journal. The first interpretation response ID is `resp_09ceaf3dabda4791016aaedd454cc887d0958133c7c4a801f3`.

No passing evidence is claimed for image generation, Meshy assets, spatial staging, comic output, video continuation, audio preservation or final media export beyond what later dated rows and `BUILD-NOTES.md` record. As of 2026-09-20 one synthetic video clip has been generated from a clean animatic with identity references; multi-segment continuation (predecessor clip as `reference_videos[1]`) is implemented and unit-tested but has not run live.
