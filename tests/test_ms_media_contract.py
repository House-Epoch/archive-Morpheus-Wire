"""Cloud diagnostic bytes, not caller booleans, determine acceptance evidence."""
from copy import deepcopy

import pytest

from pipeline.production.media_contract import MediaContractError, record_media_contract
from tests.test_ms_frame_acceptance import setup_acceptance


@pytest.mark.asyncio
async def test_contract_recorder_checks_actual_cloud_bytes_before_any_database_verdict():
    db, board, options, put, *_ = await setup_acceptance()
    original_select = db.select_rows

    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_budgets':
            return [{'project_id': options['project_id']}]
        return await original_select(table, filters=filters, columns=columns)

    db.select_rows = select
    proof = db.media_contract_proofs[options['artifact_reference']['artifact_id']]
    arguments = {key: options[key] for key in ('run_id', 'user_id')}
    arguments.update(attempt_id=options['image_attempt_id'], request_digest=proof['request_digest'],
        output_reference=proof['output_reference'], diagnostic_reference=proof['diagnostic_reference'],
        contract_warnings=[], namespace=board.cloud.namespace)
    result = await record_media_contract(db, **arguments)
    assert result['p_contract_warnings'] == []
    db.rpc.reset_mock()
    warning = [{'code': 'provider_output_format_mismatch'}]
    arguments['diagnostic_reference'] = await put({'format': 'ms.media_contract_diagnostic/v1',
        'request_digest': proof['request_digest'], 'output_reference': proof['output_reference'], 'contract_warnings': warning})
    with pytest.raises(MediaContractError, match='warnings differ'):
        await record_media_contract(db, **arguments)
    db.rpc.assert_not_awaited()
    arguments['contract_warnings'] = warning
    assert (await record_media_contract(db, **arguments))['p_contract_warnings'] == warning
    db.rpc.reset_mock()
    borrowed = deepcopy(arguments)
    borrowed['request_digest'] = 'b'*64
    with pytest.raises(MediaContractError, match='exact paid request'):
        await record_media_contract(db, **borrowed)
    db.rpc.assert_not_awaited()
