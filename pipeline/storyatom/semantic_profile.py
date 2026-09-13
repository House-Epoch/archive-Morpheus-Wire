"""Consumer preflight over the installed vendor roster, new saved runs only."""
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
    return plan
