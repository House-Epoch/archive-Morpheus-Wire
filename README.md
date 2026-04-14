# Morpheuse Wire

Morpheuse Wire is a Railway-ready project directory that uses Supabase for:

- email sign-in
- global whitelist grants
- admin and super-admin privilege tiers
- 24-hour trial access
- project metadata and cover assets
- locked-state contact requests

## Stack

- React + Vite frontend
- Express API for privileged access decisions
- Supabase Auth, Postgres, and Storage
- Docker deploy target for Railway

## Environment

Copy `.env.example` to `.env` and fill in the values.

Required values:

- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_PROJECT_ASSET_BUCKET`
- `SUPER_ADMIN_EMAILS`

## Local development

```bash
npm install
npm run dev
```

- frontend: `http://localhost:5173`
- API: `http://localhost:8080`

## Supabase setup

1. Create a Supabase project.
2. Enable email OTP or magic-link auth.
3. Set the site URL to your Railway domain and `http://localhost:5173` for local development.
4. Run the SQL in [supabase/schema.sql](./supabase/schema.sql).
5. Create the `project-assets` storage bucket if you do not want the SQL migration to do it for you.

## Railway deploy

1. Add the repository to Railway from GitHub.
2. Set the same environment variables from `.env.example`.
3. Deploy using the included `Dockerfile`.
4. Point your Supabase Auth redirect URL at the Railway domain.

## Access model

- `super_admin`
  - can create or revoke admins, members, and trial users
- `admin`
  - can grant 24-hour trials and manage project metadata
- `member`
  - has persistent access
- `trial`
  - access automatically expires after 24 hours

Users without an active grant see a locked directory screen and can submit an access request to `info@houseepoch.com`.
