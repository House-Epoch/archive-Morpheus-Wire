"""Consumer preflight over the installed vendor roster, new saved runs only."""
import re

from core.vendor_pins import vendors_root
from pipeline.directing.sequential_contract import STORY_PROFILE, authoring_waves
from pipeline.storyatom.contracts import contract_call_sync, HandoffContractError


def saved_semantic_plan(config: dict, scope: str) -> dict | None:
    profile = config.get('storyProfile')
    if profile is None:
        return None
    if profile != STORY_PROFILE or config.get('semanticOutputContract') != 'single_complete_output':
        raise HandoffContractError('Unsupported saved semantic profile or output contract')
    freedom, expand = config.get('creativeFreedom'), config.get('expandPrompt')
    expected = authoring_waves(freedom=freedom, expand_prompt=expand)
    plan = contract_call_sync({'operation': 'semantic_profile', 'context': {
        'profile': profile, 'freedom': freedom, 'scope': scope, 'expand_prompt': expand}})['result']
    if (plan['waves'] != list(expected) or plan['format'] != profile
            or plan['semantic_continuation'] is not False or plan['output_contract'] != 'single_complete_output'):
        raise HandoffContractError('Installed vendor semantic roster differs from saved consumer contract')
    from pipeline.storyatom.graph_authority import FORMAT, RETIRED_AGENTS, RETIRED_PREFIXES
    capability = plan.get('graph_contract', {})
    if (capability.get('format') != FORMAT
            or capability.get('derived_context_is_graph_authority') is not False
            or capability.get('retired_namespaces') != list(RETIRED_PREFIXES)
            or 'storyatom.audience_context/v1' not in capability.get('optional_derived_context', [])
            or any(call.get('agent') in RETIRED_AGENTS for call in plan['calls'])):
        raise HandoffContractError('Installed vendor lacks the explicit graph authority v2 capability')
    # The vendor's generic mandate fallback is not an emit contract. Validate
    # the shipped code assets before allowing this new profile to dispatch its
    # first paid agent, including agents scheduled in later waves.
    for call in plan['calls']:
        agent = call['agent']
        if not isinstance(agent, str) or not re.fullmatch(r'[a-z][a-z0-9_]*', agent):
            raise HandoffContractError('Installed semantic roster has an invalid agent identity')
        for filename in ('1_role.md', '2_emit.md'):
            path = vendors_root() / 'story_atom' / 'agent_prompts' / 'agents' / agent / filename
            try:
                present = bool(path.read_text(encoding='utf-8').strip())
            except (OSError, UnicodeError):
                present = False
            if not present:
                raise HandoffContractError(f'Semantic prompt preflight failed: {agent}/{filename} is missing or empty',
                                           code='SEMANTIC_PROMPT_MISSING')
    return plan
