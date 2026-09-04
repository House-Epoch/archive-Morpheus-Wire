"""The newest rate-card migration equals the code's rate card.

`morpheuswire_model_pricing` (read by the DB trigger and the admin console)
drifted from `core/usage_tracking.FALLBACK_PRICING` (what the runtime bills
from) for months: nano-banana-2-lite at 0.039 vs 0.034, grok-4.5 cached at
0.50 vs 0.30, and no rows at all for seedance-2.5, grok-4.6 or gpt-5.6-sol
(2026-09-04 Production Audit, M-6). This test fails whenever the code changes
without a regenerated migration.
"""
from __future__ import annotations

import re
from pathlib import Path

from core import financials as fin
from core.usage_tracking import FALLBACK_PRICING, lookup_pricing_row
from scripts.generate_rate_card_migration import render_rate_card_migration

MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"
_NAME = re.compile(r"^(\d{8})\d{6}_rate_card_sync_(\d{4}_\d{2}_\d{2})\.sql$")


def _newest_sync_migration() -> tuple[Path, str]:
    candidates = []
    for path in MIGRATIONS.glob("*_rate_card_sync_*.sql"):
        match = _NAME.match(path.name)
        if match:
            candidates.append((match.group(1), path, match.group(2).replace("_", "-")))
    assert candidates, "no *_rate_card_sync_*.sql migration; run scripts/generate_rate_card_migration.py"
    candidates.sort()
    _stamp, path, effective = candidates[-1]
    return path, effective


def test_newest_rate_card_migration_equals_the_code_rate_card() -> None:
    path, effective = _newest_sync_migration()
    expected = render_rate_card_migration(effective)
    actual = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == expected, (
        f"{path.name} is out of date with FALLBACK_PRICING; regenerate with "
        f"`python scripts/generate_rate_card_migration.py --effective <date>` into a new file"
    )


def test_every_rate_card_row_is_in_the_migration() -> None:
    path, _effective = _newest_sync_migration()
    text = path.read_text(encoding="utf-8")
    for (provider, model), _row in FALLBACK_PRICING.items():
        assert f"'{provider}', '{model.replace(chr(39), chr(39) * 2)}'" in text, (provider, model)


def test_default_text_model_is_priced_and_matches_llm_cost_per_1m() -> None:
    row = lookup_pricing_row("xai", fin.DEFAULT_TEXT_MODEL)
    assert row is not None, f"DEFAULT_TEXT_MODEL {fin.DEFAULT_TEXT_MODEL} has no rate-card row"
    assert abs(row.input_per_1m_usd - fin.LLM_COST_PER_1M["input"]) < 1e-9
    assert abs(row.output_per_1m_usd - fin.LLM_COST_PER_1M["output"]) < 1e-9
    assert abs(row.reasoning_per_1m_usd - fin.LLM_COST_PER_1M["reasoning"]) < 1e-9
    assert abs(row.cached_input_per_1m_usd - fin.LLM_COST_PER_1M["cached_input"]) < 1e-9


def test_grok_latest_alias_resolves_to_the_pinned_model() -> None:
    alias = lookup_pricing_row("xai", "grok-latest")
    pinned = lookup_pricing_row("xai", fin.DEFAULT_TEXT_MODEL)
    assert alias is not None and pinned is not None
    assert (alias.input_per_1m_usd, alias.output_per_1m_usd, alias.cached_input_per_1m_usd) == (
        pinned.input_per_1m_usd,
        pinned.output_per_1m_usd,
        pinned.cached_input_per_1m_usd,
    )


def test_story_atom_openai_model_is_priced() -> None:
    row = lookup_pricing_row("openai", "gpt-5.6-sol")
    assert row is not None and row.input_per_1m_usd > 0 and row.output_per_1m_usd > 0


def test_video_input_images_have_a_rate_card_row() -> None:
    row = lookup_pricing_row("xai", "grok-imagine-video-1.5:image-input")
    assert row is not None and row.unit == "image" and abs(row.per_call_usd - 0.01) < 1e-9
