import pytest
from core.usage_tracking import estimate_token_cost, _token_component_costs

@pytest.mark.parametrize('tokens,cached,expected', [(272000,0,2.77),(273000,10000,5.355)])
def test_astra_rate_and_long_context_components(tokens,cached,expected):
    args=dict(provider='openai',model='gpt-6-astra',input_tokens=tokens,cached_input_tokens=cached,output_tokens=1000,reasoning_tokens=500)
    assert estimate_token_cost(**args)==pytest.approx(expected)
    assert sum(_token_component_costs(**args).values())==pytest.approx(expected)


def test_live_astra_cache_writes_are_not_double_counted():
    args=dict(provider='openai',model='gpt-6-astra',input_tokens=40328,cache_write_tokens=40325,output_tokens=6142,reasoning_tokens=33)
    assert estimate_token_cost(**args)==pytest.approx(0.8111925, abs=0.000001)
    assert sum(_token_component_costs(**args).values())==pytest.approx(0.8111925, abs=0.000001)


def test_sol_uses_the_same_cache_write_and_context_rules():
    from core.usage_tracking import estimate_token_cost
    assert estimate_token_cost(provider="openai",model="gpt-5.6-sol",input_tokens=300000,
        output_tokens=10000,reasoning_tokens=1000,cached_input_tokens=100000,
        cache_write_tokens=50000) == pytest.approx(2.08)
