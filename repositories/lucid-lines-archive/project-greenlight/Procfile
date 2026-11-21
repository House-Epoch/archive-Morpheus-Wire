# Project Greenlight — process definitions
#
# Run both processes locally:
#   honcho start
#   # or separately:
#   uvicorn greenlight.api.main:app --host 0.0.0.0 --port 8000
#   python -m arq greenlight.core.worker.WorkerSettings
#
# On Railway/Heroku: deploy two services, one per process type.
# Set REDIS_URL on both services to the same Redis instance.
# If REDIS_URL is not set, the API falls back to in-process asyncio tasks.

web: uvicorn greenlight.api.main:app --host 0.0.0.0 --port ${PORT:-8000}
worker: python -m arq greenlight.core.worker.WorkerSettings
