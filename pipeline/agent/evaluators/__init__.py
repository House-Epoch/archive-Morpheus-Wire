"""LLM-driven, schema-out evaluators.

An evaluator takes N typed ContextSnapshot inputs, runs one LLM call
(often vision) whose output must form-fill a strict pydantic schema, and
returns a typed EvaluatorResult. Never mutates. Distinct from context-query
tools because evaluators call the LLM; distinct from skills because
evaluators never mutate.
"""

from __future__ import annotations

EVALUATORS: list[str] = []
