from __future__ import annotations

from observability.pii_redactor import redact_payload


def test_uuid_correlation_ids_are_not_misclassified_as_cards() -> None:
    run_id = "0d07738b-82fa-4e4a-83c1-073e027a694d"

    redacted = redact_payload({"query": f"run_id=eq.{run_id}"})

    assert redacted["query"] == f"run_id=eq.{run_id}"


def test_only_luhn_valid_card_candidates_are_masked() -> None:
    redacted = redact_payload(
        {
            "valid": "card 4242-4242-4242-4242",
            "not_a_card": "identifier 1234-5678-9012-3456",
        }
    )

    assert redacted["valid"] == "card [CC]"
    assert redacted["not_a_card"] == "identifier 1234-5678-9012-3456"
