from workers.director_result import director_failure_fields


def test_contract_errors_preserve_machine_ownership_and_cause():
    fields = director_failure_fields({'status': 'needs_input', 'reason_code': 'storyatom_invalid_shape',
        'runtime_classification': {'requires_user_input': False}})
    assert fields == {'failureClass': 'contract_validation', 'failureCause': 'storyatom_invalid_shape',
        'requiresUserInput': False, 'retryable': False}


def test_explicit_human_decision_remains_human_and_wait_is_retryable():
    assert director_failure_fields({'status': 'pending_review'})['requiresUserInput'] is True
    assert director_failure_fields({'status': 'needs_input', 'repairability': 'human_input_required'})['requiresUserInput'] is True
    fields = director_failure_fields({'status': 'awaiting_provider'}, waiting=True)
    assert fields['retryable'] is True and fields['requiresUserInput'] is False
