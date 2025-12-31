# Morpheus Scripts - Development & Deployment Guide

This guide explains how to set up and use the three-tier environment system for Morpheus Scripts.

## Environment Overview

| Environment | Purpose | When to Use |
|-------------|---------|-------------|
| **Development** | Local coding, feature development | Writing new features, debugging |
| **Staging** | Testing, QA, pre-release validation | Testing before production release |
| **Production** | Live application for end users | Stable, tested releases only |

---

## Quick Start

### 1. First-Time Setup

```bash
# Make scripts executable
chmod +x scripts/*.sh
chmod +x .claude/hooks/*.sh

# Run interactive environment setup
./scripts/setup-env.sh
```

### 2. Start Development Servers

```bash
# Start backend + frontend
./scripts/dev-start.sh

# For cloud development (Claude Code), also start tunnel
./scripts/tunnel-start.sh
```

### 3. Access Your App

- **Local Development:**
  - Frontend: http://localhost:3000
  - Backend API: http://localhost:8000
  - API Docs: http://localhost:8000/docs

- **Cloud Development (via tunnel):**
  - URLs saved to `.claude/tunnel-*.url`
  - Check tunnel output for public URLs

---

## Cloud Development with Claude Code

When developing in Claude Code (cloud environment), you need tunneling to access your running servers from a browser.

### Automatic Setup

The session start hook (`.claude/hooks/session-start.sh`) automatically:
1. Checks for environment configuration
2. Sets up Python virtual environment
3. Installs Node.js dependencies
4. Provides instructions for starting servers

### Manual Workflow

```bash
# 1. Start development servers
./scripts/dev-start.sh

# 2. Start tunnels for external access
./scripts/tunnel-start.sh

# 3. Get your public URLs
cat .claude/tunnel-backend.url
cat .claude/tunnel-frontend.url

# 4. When done, stop everything
./scripts/dev-stop.sh
```

### Tunnel Options

1. **ngrok** (Recommended)
   - Free tier available
   - Get authtoken at https://ngrok.com
   - Set `NGROK_AUTHTOKEN` in `.env`

2. **Cloudflare Tunnel** (cloudflared)
   - Free, no signup required
   - Install: `brew install cloudflared` or `apt install cloudflared`

---

## Environment Configuration

### Configuration Files

```
morpheus-scripts/
├── .env                           # Active configuration (gitignored)
├── .env.example                   # Template (committed)
├── config/
│   ├── env.development.example    # Dev environment template
│   ├── env.staging.example        # Staging environment template
│   └── env.production.example     # Production environment template
└── frontend/
    └── .env.local                 # Frontend-specific (gitignored)
```

### Setting Up an Environment

```bash
# Option 1: Interactive setup
./scripts/setup-env.sh

# Option 2: Manual setup
cp config/env.development.example .env
# Edit .env with your values
```

### Required Secrets

| Variable | Description | Where to Get |
|----------|-------------|--------------|
| `SUPABASE_URL` | Your Supabase project URL | Supabase Dashboard |
| `SUPABASE_ANON_KEY` | Public anon key | Supabase Dashboard → Settings → API |
| `SUPABASE_SERVICE_KEY` | Service role key | Supabase Dashboard → Settings → API |
| `XAI_API_KEY` | Grok API key | xAI Console |
| `ANTHROPIC_API_KEY` | Claude API key | Anthropic Console |
| `GOOGLE_API_KEY` | Gemini API key | Google AI Studio |
| `NGROK_AUTHTOKEN` | Tunnel auth (optional) | ngrok.com Dashboard |

---

## Docker Usage

### Development with Docker

```bash
# Start all services
docker-compose up

# Start in background
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

### Staging with Docker

```bash
docker-compose -f docker-compose.yml -f docker-compose.staging.yml up -d
```

### Production with Docker

```bash
docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

---

## Git Workflow

### Branch Strategy

```
main (production deployments) ← PROTECTED: only accepts PRs from develop
  │
  └── develop (staging deployments)
        │
        ├── feature/new-feature
        ├── feature/another-feature
        └── bugfix/fix-issue
```

### Branch Protection Rules

**`main` branch is PROTECTED:**
- Cannot push directly to `main`
- Only accepts pull requests from `develop` branch
- Requires CI tests to pass
- Enforced by both local git hooks and GitHub Actions

**To enable protection locally:**
```bash
./scripts/setup-hooks.sh
```

### Workflow

1. Create feature branch from `develop`:
   ```bash
   git checkout develop
   git pull origin develop
   git checkout -b feature/my-feature
   ```

2. Make changes and commit:
   ```bash
   git add .
   git commit -m "Add my feature"
   ```

3. Push and create PR to `develop`:
   ```bash
   git push -u origin feature/my-feature
   # Create PR on GitHub
   ```

4. After testing on staging, merge `develop` → `main` for production

---

## Deployment

### Option 1: Platform Deployment (Recommended)

**Frontend (Vercel):**
1. Connect GitHub repo to Vercel
2. Set root directory to `frontend`
3. Add environment variables in Vercel dashboard
4. Deploy

**Backend (Railway/Render):**
1. Connect GitHub repo
2. Set root directory to `backend`
3. Set build command: `pip install -r requirements.txt`
4. Set start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add environment variables
6. Deploy

### Option 2: Docker Deployment

Build and push images, then deploy to your container platform:

```bash
# Build images
docker build -f docker/Dockerfile.backend -t morpheus-backend:latest --target production .
docker build -f docker/Dockerfile.frontend -t morpheus-frontend:latest --target production .

# Push to registry
docker push your-registry/morpheus-backend:latest
docker push your-registry/morpheus-frontend:latest
```

---

## Scripts Reference

| Script | Purpose |
|--------|---------|
| `scripts/setup-env.sh` | Interactive environment configuration |
| `scripts/setup-hooks.sh` | Install git hooks for branch protection |
| `scripts/dev-start.sh` | Start development servers |
| `scripts/dev-stop.sh` | Stop all servers |
| `scripts/tunnel-start.sh` | Start tunnels for cloud access |

---

## Troubleshooting

### Servers won't start
- Check `.claude/backend.log` and `.claude/frontend.log`
- Ensure ports 3000 and 8000 are available
- Verify `.env` file exists and has required values

### Tunnel not working
- Ensure ngrok authtoken is configured
- Check `.claude/tunnel-*.log` for errors
- Try stopping and restarting tunnels

### Environment variables not loading
- Ensure `.env` file is in project root
- Check file permissions: `chmod 600 .env`
- Restart servers after changing `.env`

### Docker issues
- Ensure Docker daemon is running
- Check available disk space
- Try `docker-compose down -v` to reset volumes
