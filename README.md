# Morpheus homepage ("web home")

The internal-preview download site for Morpheus Wire: make an account (email + password, confirmed
by email) or sign in, accept the beta terms, download the Windows installer.

- **Live:** https://web-home-production-345d.up.railway.app
- **Railway:** project `morpheuse-wire`, environment `production`, service `web-home`, volume
  `web-home-volume` mounted at `/data` (the installer).
- **Supabase:** project `morpheus-wire` (`kvxxkubbdhexasypmvil`, House Epoch org): accounts, the
  terms, acceptances, downloads, password-recovery codes.
- **Email:** Resend, from `no-reply@morpheuswire.io` (Supabase sends the confirmation email through
  Resend SMTP; the server sends recovery codes through Resend's API).
- **Keys:** the `MORPHEUS_HOMEPAGE_WEB_HOME` block in the central env library. The Resend key is
  `RESEND_API` in `Dropbox/bots/CENTRAL_ACCESS_LIBRARY.env` (it has `morpheuswire.io` verified).

## How it works

| Piece | Where |
|---|---|
| Page (React, Vite) | `src/`: email → password (sign in, or make an account) → beta terms → download; settings; team console |
| Sign-up | `supabase.auth.signUp` in the browser. Supabase emails a link (template `supabase/templates/confirm.html`) back to the page with a token hash; the page verifies it, which confirms the email and signs the person in. Works on any device |
| Sign-in | `supabase.auth.signInWithPassword`. The page sends its access token to the server as a Bearer token |
| Forgot password | "Sign in, or forgot it? Change your password" under the password. The server emails 8 random digits (Resend), good for 10 minutes, 5 tries, one at a time (a new code retires the old one; at most one a minute and five an hour). Only a keyed hash is stored. The code plus a new password changes it, then the page signs in |
| Terms | `terms.json`, published into `beta_terms` once per version. Acceptances (`beta_terms_acceptances`) record the version, the SHA-256 of the text, time, IP and browser. Database triggers refuse edits and deletes, even with the server's key |
| Tables | Row-level security on, no policies, no grants for `anon`/`authenticated`: only the server (secret key) reads and writes them. Migrations in `supabase/migrations/` |
| Installer | On the volume (`/data/<RELEASE_FILE_NAME>`). `/api/download` checks the session and accepted terms, records the download, then returns a link signed with `DOWNLOAD_LINK_SECRET` that expires in 15 minutes and is tied to that account; `/api/file` streams the file from the volume (resumable with Range requests, never held in memory) |
| Settings | `#/settings`: the account, every terms version accepted (as written, with its fingerprint), downloads |
| Team console | Confirmed `@houseepoch.com` accounts see the number of accounts and Brand files (`#/branding`) in the menu to the right of the card |

## Service variables (Railway `web-home`)

| Variable | |
|---|---|
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` | The Supabase project. The publishable key goes to the browser; the secret key never leaves the server |
| `RESEND_API_KEY` | Sends the recovery codes |
| `FILE_DIR` | `/data` (the volume) |
| `RELEASE_FILE_NAME`, `RELEASE_VERSION` | `Morpheus-Wire-Setup-0.5.0.exe`, `0.5.0` |
| `DOWNLOAD_LINK_SECRET`, `ADMIN_UPLOAD_TOKEN` | Long random secrets |
| `NODE_ENV` | `production` |
| `DOWNLOAD_URL` | Optional: hand out this link instead of the file on the volume |

## Supabase

```bash
cd apps/morpheus-homepage
export SUPABASE_ACCESS_TOKEN=...      # SUPABASE_PERSONAL_ACCESS_TOKEN in the library
export SUPABASE_DB_PASSWORD=...       # MORPHEUS_HOMEPAGE_SUPABASE_DB_PASSWORD
supabase link --project-ref kvxxkubbdhexasypmvil
supabase db push                      # the tables, triggers and functions
RESEND_SMTP_KEY=... node scripts/supabase-auth.mjs   # confirm email, template, Resend SMTP, redirect URLs
```

`scripts/supabase-auth.mjs` sets: email confirmation required, passwords of at least 10 characters,
the branded confirmation email, Resend SMTP (`smtp.resend.com:465`, user `resend`) from
`no-reply@morpheuswire.io`, 200 emails an hour, and the redirect URLs (this site, app.morpheuswire.io,
localhost:3010). Add a new domain with `SITE_URL=` / `EXTRA_REDIRECT_URLS=`.

## Ship a new installer

Build it (`apps/morpheus-studio`: `npm run build:exe`), then upload it to the volume. The server
hashes it on the way in and the page shows the new size and SHA-256:

```bash
EXE=apps/morpheus-studio/release/Morpheus-Wire-Setup-0.5.0.exe
curl -T "$EXE" \
  -H "Authorization: Bearer $MORPHEUS_HOMEPAGE_ADMIN_UPLOAD_TOKEN" \
  -H "X-Content-SHA256: $(sha256sum "$EXE" | cut -d' ' -f1)" \
  https://web-home-production-345d.up.railway.app/api/admin/upload
```

With `X-Content-SHA256` the server refuses an upload that arrived damaged. The new file replaces the
old one only when complete; downloads already running finish on the old file. One upload at a time.
For a new version, set `RELEASE_FILE_NAME` and `RELEASE_VERSION` first, then upload.

## Security, logs and data

- **Headers:** HSTS, a strict Content-Security-Policy (own scripts only; Google Fonts; Supabase for
  sign-in), no framing, `nosniff`, a locked-down Permissions-Policy.
- **Abuse:** Supabase limits sign-in and sign-up; the server limits the email check (60 per 10
  minutes per address) and recovery (10 requests, 20 code tries per 10 minutes per address, 5 tries
  per code). Railway's edge sets the client address, so a forged `X-Forwarded-For` does not reset
  the count (checked live).
- **What is public:** the page, the brand files in `/brand`, `/api/config` (the Supabase URL and
  publishable key, which are public by design), `/api/terms`. Everything else needs a signed-in,
  confirmed account; the volume is never served except the installer through a signed link.
- **Logs:** one JSON line per request and per event (`auth.*`, `recover.*`, `terms.*`,
  `download.link`, `download.served` / `download.interrupted`, `upload*`, `error`), with Railway's
  request id. Accounts appear by id; passwords, tokens, codes and link signatures are never logged.
- **Data:** Supabase keeps daily backups of the database (Pro plan). The volume holds only the
  installer, which can always be uploaded again from the build. One replica (Railway volumes allow
  one; the rate limits are in memory).

## Develop

```bash
npm install
cp .env.example .env      # Supabase keys, RESEND_API_KEY, FILE_DIR=apps/morpheus-homepage/.data (Node 24)
npm run dev:server        # API on :3000
npm run dev               # page on :5180 (proxies /api)
```

Railway builds with `npm run build` and starts with `npm start` (`railway.json`); health check `/healthz`.

<!-- Standalone homepage repository deployment trigger -->

Standalone deployment source: main branch.
