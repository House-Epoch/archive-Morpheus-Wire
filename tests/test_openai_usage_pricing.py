import pytest
from storyatom.usage.calculator import price_call, enrich_call_record, build_usage_report
from storyatom.wiki.model import _list_prices_for_model


def test_astra_live_cache_write_usage_is_priced_once():
    raw = {'prompt_tokens':40328,'completion_tokens':6142,'total_tokens':46470,
        'prompt_tokens_details':{'cached_tokens':0,'cache_write_tokens':40325},
        'completion_tokens_details':{'reasoning_tokens':33}}
    call = enrich_call_record(role='dialogue_agent',provider='openai',model='gpt-6-astra',usage_raw=raw)
    assert call['total_cost_usd'] == pytest.approx(.8111925,abs=.000001)
    assert sum(x['amount_usd'] for x in call['invoice_items']) == pytest.approx(.8111925,abs=.000001)
    assert call['total_tokens']==46470
    assert build_usage_report([call])['totals']['total_cost_usd']==pytest.approx(.8111925,abs=.000001)


@pytest.mark.parametrize('model,scale',[('gpt-6-astra',1),('gpt-5.6-sol',.4)])
def test_openai_long_context_cache_and_reasoning(model,scale):
    raw={'input_tokens':300000,'output_tokens':10000,'input_tokens_details':{'cached_tokens':100000,'cache_write_tokens':50000},'output_tokens_details':{'reasoning_tokens':1000}}
    result=price_call(provider='openai',model=model,usage=raw)
    assert result['total_cost_usd']==pytest.approx(5.2*scale)
    assert result['long_context'] is True
    assert _list_prices_for_model(model)['price_input_per_1m']==10*scale
