"""OpenTelemetry bootstrap for Morpheus Wire services.

Configures tracing (OTLP export) and metrics when the OTel SDK packages are
available.  Tolerates missing packages gracefully so local-dev and minimal
Docker images boot without the OTel extras.

Usage (idempotent — safe to call multiple times)::

    from observability.otel_setup import configure_otel
    configure_otel("morpheuswire-gateway", "abc123")

Environment variables (standard OTel + Morpheus Wire overrides):

- ``OTEL_EXPORTER_OTLP_ENDPOINT`` — collector gRPC endpoint (default: none → no-op)
- ``OTEL_SERVICE_NAME`` — overrides the ``service_name`` argument
- ``OTEL_RESOURCE_ATTRIBUTES`` — extra resource attributes (k=v,k=v)
- ``MORPHEUSWIRE_OTEL_ENABLED`` — set ``0`` to force-disable even when SDK present
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger("observability.otel")

_CONFIGURED = False


def configure_otel(
    service_name: str = "morpheuswire",
    service_version: str = "dev",
) -> bool:
    """Initialise OpenTelemetry tracing + metrics.  Returns True on success."""
    global _CONFIGURED
    if _CONFIGURED:
        return True

    if os.getenv("MORPHEUSWIRE_OTEL_ENABLED", "1").strip().lower() in ("0", "false", "no"):
        logger.info("otel_disabled_by_env")
        return False

    endpoint = (os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip()
    if not endpoint:
        logger.debug("otel_no_endpoint — OTel export disabled (no OTEL_EXPORTER_OTLP_ENDPOINT)")
        _CONFIGURED = True
        return True

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    except ImportError as exc:
        logger.warning("otel_sdk_missing — install opentelemetry-sdk + opentelemetry-exporter-otlp: %s", exc)
        return False

    try:
        resource_attrs: dict[str, Any] = {
            "service.name": os.getenv("OTEL_SERVICE_NAME") or service_name,
            "service.version": service_version,
            "deployment.environment": os.getenv("RAILWAY_ENVIRONMENT_NAME", "development"),
        }
        railway_replica = os.getenv("RAILWAY_REPLICA_ID")
        if railway_replica:
            resource_attrs["service.instance.id"] = railway_replica

        extra_attrs = os.getenv("OTEL_RESOURCE_ATTRIBUTES", "")
        for pair in extra_attrs.split(","):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                resource_attrs[k.strip()] = v.strip()

        resource = Resource.create(resource_attrs)
        provider = TracerProvider(resource=resource)
        exporter = OTLPSpanExporter(endpoint=endpoint, insecure=endpoint.startswith("http://"))
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        _CONFIGURED = True
        logger.info(
            "otel_configured service=%s version=%s endpoint=%s",
            resource_attrs["service.name"],
            service_version,
            endpoint,
        )
        return True

    except Exception as exc:
        logger.warning("otel_configure_failed error=%s", exc)
        return False


def get_tracer(name: str = "morpheuswire") -> Any:
    """Return an OTel tracer (or a no-op proxy if the SDK is missing)."""
    try:
        from opentelemetry import trace
        return trace.get_tracer(name)
    except ImportError:
        return _NoOpTracer()


def current_trace_and_span_ids() -> tuple[str, str]:
    """Return lowercase W3C trace/span IDs for the active valid span."""
    try:
        from opentelemetry import trace

        context = trace.get_current_span().get_span_context()
        if not context or not context.is_valid:
            return "", ""
        return f"{context.trace_id:032x}", f"{context.span_id:016x}"
    except Exception:
        return "", ""


def current_traceparent() -> str:
    trace_id, span_id = current_trace_and_span_ids()
    return f"00-{trace_id}-{span_id}-01" if trace_id and span_id else ""


class _NoOpSpan:
    """Minimal no-op span for environments without the OTel SDK."""

    def __enter__(self) -> "_NoOpSpan":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def set_attribute(self, key: str, value: Any) -> None:
        pass

    def set_status(self, *args: object, **kwargs: object) -> None:
        pass

    def record_exception(self, exc: BaseException, **kwargs: object) -> None:
        pass


class _NoOpTracer:
    def start_as_current_span(self, name: str, **kwargs: Any) -> _NoOpSpan:
        return _NoOpSpan()
