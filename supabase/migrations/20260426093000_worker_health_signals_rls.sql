CREATE TABLE IF NOT EXISTS public.worker_health_signals (
    worker_name TEXT NOT NULL,
    service_name TEXT NOT NULL,
    breaker_state TEXT NOT NULL DEFAULT 'closed',
    error_rate_60s FLOAT NOT NULL DEFAULT 0.0,
    avg_latency_ms FLOAT NOT NULL DEFAULT 0.0,
    p99_latency_ms FLOAT NOT NULL DEFAULT 0.0,
    concurrency_level INT NOT NULL DEFAULT 4,
    sensitivity_text TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (worker_name, service_name)
);

CREATE INDEX IF NOT EXISTS idx_worker_health_updated
    ON public.worker_health_signals (updated_at);

ALTER TABLE IF EXISTS public.worker_health_signals ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE public.worker_health_signals IS
    'Service-role-only worker heartbeat table used for Replicate health coordination.';
