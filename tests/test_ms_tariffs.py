from dataclasses import replace

import pytest

from pipeline.production.tariffs import Meter, TariffSnapshot, UnpricedRoute


def tariff():
    return TariffSnapshot('test-tariff-v1', 'test-provider', 'test-model', 'generate',
                          '2026-09-05T00:00:00Z',
                          (Meter('input_tokens', 3, 10), Meter('output_tokens', 7, 10)),
                          fees_and_taxes_included=True)


def test_independent_input_output_rounding_never_loses_fractional_charges():
    assert tariff().maximum_charge({'input_tokens': 1, 'output_tokens': 1}) == 2


def test_fees_are_inside_the_reserved_maximum():
    value = replace(tariff(), fixed_micro_usd=100, surcharge_basis_points=1500,
                    fees_and_taxes_included=False, additional_max_micro_usd=25)
    assert value.maximum_charge({'input_tokens': 10, 'output_tokens': 10}) == 152
    assert value.reservation_snapshot({'input_tokens': 10, 'output_tokens': 10})['maximum_micro_usd'] == 152


@pytest.mark.parametrize('quantities', [{}, {'output_tokens': 10},
    {'input_tokens': 1, 'output_tokens': 1, 'unpriced_reference': 1},
    {'input_tokens': True, 'output_tokens': 1},
    {'input_tokens': 1, 'output_tokens': -1},
    {'input_tokens': 1, 'output_tokens': 1.5}])
def test_missing_unknown_or_unbounded_meter_blocks(quantities):
    with pytest.raises(UnpricedRoute):
        tariff().maximum_charge(quantities)


def test_unpriced_fees_and_overflow_block():
    with pytest.raises(UnpricedRoute):
        replace(tariff(), fees_and_taxes_included=False).maximum_charge({'input_tokens': 1, 'output_tokens': 1})
    with pytest.raises(UnpricedRoute):
        Meter('duration', 9_223_372_036_854_775_807).bound(2)


def test_generated_duration_includes_retries_and_overlap():
    video = TariffSnapshot('test-video-v1', 'test-provider', 'video', 'extend',
                           '2026-09-05T00:00:00Z', (Meter('generated_ms', 10),),
                           fees_and_taxes_included=True)
    # Two attempts of eight seconds each, including a two-second overlap.
    # Delivered duration does not reduce the bound on purchased generation.
    assert video.maximum_charge({'generated_ms': 16000}) == 160000
