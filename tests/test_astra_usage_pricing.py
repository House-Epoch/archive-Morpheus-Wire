import pytest
from core.usage_tracking import estimate_token_cost, _token_component_costs

@pytest.mark.parametrize('tokens,cached,expected', [(272000,0,2.77),(273000,10000,5.355)])
def test_astra_rate_and_long_context_components(tokens,cached,expected):
    args=dict(provider='openai',model='gpt-6-astra',input_tokens=tokens,cached_input_tokens=cached,output_tokens=1000,reasoning_tokens=500)
    assert estimate_token_cost(**args)==pytest.approx(expected)
    assert sum(_token_component_costs(**args).values())==pytest.approx(expected)
