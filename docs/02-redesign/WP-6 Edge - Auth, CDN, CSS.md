---
aliases: [WP-6, edge, jwks auth, cdn, css split]
tags: [type/workpackage, area/web, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: nothing (each of the three parts ships alone)
---
# WP-6 Edge: local JWT verification, CDN, CSS split

Three independent changes, each invisible to users except for speed and fewer
retry screens. [[ADR-005 Studio design is frozen]] applies throughout.

## Part A — verify Supabase JWTs locally

**Today** (`web/auth_middleware.py`): `require_authenticated_user` (line 260)
→ `fetch_supabase_user` (140) → `GET {SUPABASE_URL}/auth/v1/user` with three
retries; any 429/5xx → `503 Retry-After: 2` (lines 303–305). Every request
pays a GoTrue round trip and inherits GoTrue's availability.

**Target**: verify the token signature locally; call GoTrue only where
revocation matters.

1. Add `PyJWT[crypto]>=2.9,<3` to `requirements.txt` (PyJWT 2.13 is already
   installed transitively; pin it explicitly).
2. New module `web/auth_jwt.py`:
   ```python
   class SupabaseJwtVerifier:
       def __init__(self, supabase_url: str, *, jwt_secret: str = "", http: httpx.AsyncClient, cache_ttl_s: int = 600): ...
       async def verify(self, token: str) -> dict[str, Any]:
           # 1. header kid -> JWKS from f"{supabase_url}/auth/v1/.well-known/jwks.json" (cached; refetch once on unknown kid)
           # 2. jwt.decode(token, key, algorithms=["ES256","RS256"], audience="authenticated", issuer=f"{supabase_url}/auth/v1", leeway=30)
           # 3. fallback: HS256 with jwt_secret when configured and the header has no kid (legacy projects)
           # returns {"id": claims["sub"], "email": claims.get("email"), "role": claims.get("role"), "claims": claims}
   ```
   Errors map to `401` (expired, bad signature, wrong audience); JWKS fetch
   failure with a warm cache is not an error; a cold cache plus fetch failure
   is the only remaining `503`, and it should be rare.
3. `AuthMiddlewareDependencies` gains `verifier: SupabaseJwtVerifier` and
   `revocation_sensitive: Callable[[Request], bool]`. `require_authenticated_user`
   verifies locally first; when `revocation_sensitive(request)` is true
   (`DELETE /api/account`, `/api/economy/purchase-pack`, `/api/economy/subscribe`,
   `/api/account/export`), it also calls `fetch_supabase_user` and takes the
   GoTrue answer. Everything else never touches GoTrue.
4. Keep `bearer_token_from_request` and the share-token / internal-secret /
   local-dev paths unchanged.
5. Config: `SUPABASE_JWT_SECRET` optional (legacy HS256 projects). Enable
   asymmetric signing keys in the Supabase dashboard (Auth → JWT keys) before
   deploy if the project still signs with HS256; both paths are supported.
6. Tests (`tests/test_auth_jwt.py`): generate an ES256 keypair with
   `cryptography`, serve a JWKS through `httpx.MockTransport`, verify valid /
   expired / wrong-aud / unknown-kid / HS256-fallback; the guard test proves
   GoTrue is not called on `/bridge/projects`.

Acceptance: zero `supabase_auth_transient` log events in 7 days;
p50 auth overhead < 1 ms (measured in `gateway_metrics`).

## Part B — CDN in front of the origin

Railway has no edge cache; the Python gateway serves every static byte.

1. Move DNS for `app.morpheuswire.io` to Cloudflare (proxied CNAME → the
   Railway domain). TLS: Full (strict).
2. Cache rules: `/assets/*` → cache everything, edge TTL 1 year, honour origin
   `immutable`; `/` and `/index.html` → bypass (origin sends `no-cache`);
   `/media-styles/*`, `/images/*`, `/model-logos/*`, `/*.svg|png|ico|jpg` →
   cache 1 day until Part C hashes them.
3. Bypass cache and enable WebSockets for `/api/*`, `/bridge/*`, `/runtime/*`,
   `/auth/*`, `/ws*`, `/share/*`, `/health*`, `/ready*`, `/version`, `/metrics`.
4. Turn **off** Rocket Loader, Auto Minify, Email Obfuscation, Mirage: they
   rewrite the bundle. Turn on Brotli.
5. Client IP: the gateway's rate limits and audit rows read the peer address.
   Add `MORPHEUSWIRE_TRUSTED_PROXY=cloudflare` and, when set, read
   `CF-Connecting-IP` in `web/gateway_app.py`'s client-ip helper (and only
   accept it from Cloudflare's published ranges).
6. `MORPHEUSWIRE_ALLOWED_ORIGINS` unchanged. Verify `GET /version` through
   the edge shows `cf-cache-status: DYNAMIC` and `/assets/index-*.js` shows `HIT`.

Acceptance: TTFB for the shell < 100 ms from a cold region; Railway CPU on
`web` drops measurably during page loads; no functional change.

## Part C — split `App.css` and hash static media

`src/App.css` is 25,700 lines / 508 KB, imported once in `src/App.tsx:87`,
so every visitor downloads the whole product's styles before first paint.
Vite already code-splits JS per lazy surface (`App.tsx:17–51`); CSS follows
the same boundaries when it is imported from inside the lazy module.

1. Write `scripts/split_app_css.py`:
   - parse `App.css` into rule blocks (top-level `{…}` including nested media
     queries kept whole);
   - build a class-token → component index by grepping `className=`,
     `class:` and `data-testid` usage under `src/components/**`;
   - assign each block to the surface whose components own **all** of its
     class tokens: `workspace` (ProjectWorkspace subtree incl. timeline,
     panels, chat), `admin` (admin-console/*), `onboarding`, `billing`,
     `landing`, `legal-news`, `observer`, `auth`; anything shared or
     unmatched stays in `base`;
   - emit `src/styles/base.css` and `src/styles/<surface>.css`, preserving
     rule order within each file and the original text byte-for-byte.
2. Import `./styles/base.css` in `App.tsx`; import `../styles/workspace.css`
   at the top of `components/ProjectWorkspace.tsx`, `admin.css` in
   `AdminConsoleWorkspace.tsx`, and so on for each lazy entry file.
3. Verify with pixel diffs: run the six Playwright specs with
   `expect(page).toHaveScreenshot()` at three viewports (desktop, tablet
   preset, mobile preset) before and after; zero pixel difference is the bar.
   Also diff the concatenation of all emitted CSS against the original
   (`diff <(cat src/styles/*.css | sort) <(sort src/App.css)`) to prove no
   rule was lost or reordered across files.
4. Hash static media: move `public/cast-*.jpg`, `location-*.jpg`,
   `storyboard-*.jpg`, `timeline-*.jpg`, `hero-lighthouse.jpg`, `closing-bg.jpg`
   and `public/media-styles/*` into `src/assets/` and import them where used,
   so Vite emits hashed, immutable URLs. Keep favicons and `public/demo/`
   (served by the gateway's featured-demo routes) in `public/`.

Acceptance: initial CSS payload < 150 KB (base only) on the landing route;
`vite build` shows one CSS file per lazy surface; screenshots identical.
