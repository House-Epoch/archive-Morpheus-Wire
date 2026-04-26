ALTER TABLE IF EXISTS public.worker_health_signals ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE public.worker_health_signals IS
    'Service-role-only worker heartbeat table used for Replicate health coordination.';
