import json
from pathlib import Path

from storyatom.agents.runner import _write_nodes
from storyatom.agents.roles import PromptSet
from storyatom.package.contracts import TILINGS
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


def test_page_prompt_schema_and_package_share_the_closed_tiling_contract():
    root = Path(__file__).resolve().parents[1]
    prompt = PromptSet(root / 'agent_prompts').authored_pack('page_agent')
    schema = json.loads((root / 'schemas/pages.schema.json').read_text(encoding='utf-8'))
    page = schema['properties']['nodes']['items']
    assert set(page['properties']['tiling']['enum']) == set(TILINGS)
    assert {'recto_verso', 'spread', 'tiling', 'panel_budget'} <= set(page['required'])
    for tiling in TILINGS:
        assert f'`{tiling}`' in prompt
    assert '`six_panel`' in prompt  # Explicitly forbids the observed live synonym.


def test_live_six_panel_synonym_is_refused_before_page_is_written(tmp_path):
    page = {
        'cid': 'page_0002', 'number': 2, 'recto_verso': 'verso',
        'tiling': 'six_panel', 'panel_budget': 6, 'spread': False,
    }
    with Store(tmp_path / 'store.db', 'story') as store:
        problems = []
        written, _ = _write_nodes(
            AGENTS['page_agent'], {'nodes': [page]}, store=store, run='test',
            scope='comic', freedom=None, problems=problems, advisories=[],
        )
        assert written == []
        assert store.node('page_0002', scope='comic') is None
        assert any('PAGE_TILING_UNKNOWN' in problem for problem in problems)

        page['tiling'] = 'six_grid'
        problems = []
        written, _ = _write_nodes(
            AGENTS['page_agent'], {'nodes': [page]}, store=store, run='test',
            scope='comic', freedom=None, problems=problems, advisories=[],
        )
        assert written == ['page_0002']
        assert problems == []
        assert store.node('page_0002', scope='comic').fields['tiling'] == 'six_grid'
