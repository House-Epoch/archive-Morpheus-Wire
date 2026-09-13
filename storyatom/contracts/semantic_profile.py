"""Executable roster export for the opt-in semantic-only consumer contract."""
from storyatom.policy import resolve_policy, RunPolicy, SCOPE_KEYS
from storyatom.waves.spec import WAVE_ORDER, agents_for, FANOUT_NONE
from . import require
from .graph_authority import capability

FORMAT = 'storyatom.semantic_only/v1'


class SemanticOnlyPolicy(RunPolicy):
    story_profile = FORMAT

    def runs_expand_prompt(self):
        return self.expand_prompt


def resolve_semantic_policy(freedom, scope, **kwargs):
    expand = kwargs.get('expand_prompt', False)
    require(freedom in ('strict', 'balanced', 'creative') and scope in SCOPE_KEYS
            and type(expand) is bool and not (freedom == 'strict' and expand),
            'INVALID_POLICY', '/policy', 'explicit supported semantic policy required')
    return SemanticOnlyPolicy(**vars(resolve_policy(freedom, scope, **kwargs)))


def semantic_profile(*, profile, freedom, scope, expand_prompt):
    require(profile == FORMAT, 'SEMANTIC_PROFILE_REQUIRED', '/profile', 'explicit profile required')
    require(freedom in ('strict', 'balanced', 'creative') and type(expand_prompt) is bool,
            'INVALID_POLICY', '/freedom', 'explicit freedom and expansion required')
    require(not (freedom == 'strict' and expand_prompt), 'INVALID_POLICY', '/expand_prompt',
            'strict extraction cannot expand source')
    policy = resolve_semantic_policy(freedom, scope, project='profile', run='profile', expand_prompt=expand_prompt)
    waves, calls = [], []
    for wave in WAVE_ORDER:
        if float(wave) >= 4:
            break
        specs = agents_for(wave, policy)
        if not specs:
            continue
        waves.append(wave)
        for spec in specs:
            require(spec.fanout == FANOUT_NONE, 'SEMANTIC_FANOUT_FORBIDDEN', '/agents',
                    'semantic agents must each produce one complete output')
            calls.append({'agent': spec.name, 'wave': wave, 'scope_sensitive': spec.scope_sensitive,
                          'emits': spec.emits, 'namespaces': list(spec.namespaces)})
    return {'format': FORMAT, 'freedom': freedom, 'scope': policy.scope.name,
            'graph_contract': capability(),
            'expand_prompt': expand_prompt, 'waves': waves, 'calls': calls,
            'output_contract': 'single_complete_output', 'semantic_continuation': False}
