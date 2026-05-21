"""Observability test harness for the Morpheus pipeline re-architecture.

Validates every API contact point, request/response schema, and inter-stage
handoff against morpheuswire_plan.md.  Produces structured JSON + human-readable
reports comparing actual behaviour to expected spec.
"""
