from __future__ import annotations

import pytest

from pipeline.ensemble.contracts import AgentQualityReport
from pipeline.ensemble.prompt_stack import read_prompt_module


def test_quality_disclosures_reject_blank_entries() -> None:
    with pytest.raises(ValueError, match="quality disclosure entries"):
        AgentQualityReport(coverage=["   "], logic_checks=["references checked"])


