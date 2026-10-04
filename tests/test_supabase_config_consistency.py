"""Detect split-project configuration before client construction or any IO."""
import base64
import json

import pytest

from core.supabase_config import SupabaseConfigurationError, validate_supabase_environment
from persistence.client import SupabaseSettings


def jwt(ref):
    payload = base64.urlsafe_b64encode(json.dumps({'ref': ref}).encode()).decode().rstrip('=')
    return 'header.' + payload + '.private-signature'


def test_split_project_aliases_fail_with_safe_actionable_diagnostic():
    env = {'SUPABASE_URL': 'https://old.supabase.co',
           'MORPHEUSWIRE_SUPABASE_URL': 'https://current.supabase.co',
           'SUPABASE_SERVICE_ROLE_KEY': 'very-private-key'}
    with pytest.raises(SupabaseConfigurationError) as error:
        validate_supabase_environment(env)
    assert error.value.code == 'supabase_configuration_mismatch'
    assert 'Align Supabase URL aliases and project keys' in str(error.value)
    assert 'very-private-key' not in str(error.value)
    assert 'https://' not in str(error.value)


def test_cross_project_key_fails_even_when_urls_match():
    env = {'SUPABASE_URL': 'https://current.supabase.co', 'SUPABASE_ANON_KEY': jwt('old')}
    with pytest.raises(SupabaseConfigurationError) as error:
        validate_supabase_environment(env)
    assert 'SUPABASE_ANON_KEY' in error.value.fields
    assert env['SUPABASE_ANON_KEY'] not in str(error.value)


def test_normalized_same_project_and_rotated_keys_are_not_access_proof():
    validate_supabase_environment({'SUPABASE_URL': 'https://CURRENT.supabase.co/',
        'VITE_SUPABASE_URL': 'https://current.supabase.co',
        'SUPABASE_SERVICE_ROLE_KEY': jwt('current'), 'SUPABASE_ANON_KEY': 'opaque-key'})


def test_distinct_local_transport_hosts_are_not_invented_project_identities():
    validate_supabase_environment({'SUPABASE_URL': 'http://kong:8000',
        'VITE_SUPABASE_URL': 'http://127.0.0.1:57421'})


@pytest.mark.parametrize('url', ['missing-scheme', 'https://secret:password@example.com',
                                'https://example.com/?apikey=secret', 'https://[invalid',
                                'https://current.supabase.co:bad',
                                'https://current.supabase.co/rest/v1'])
def test_invalid_base_url_diagnostics_never_echo_values(url):
    with pytest.raises(SupabaseConfigurationError) as error:
        validate_supabase_environment({'SUPABASE_URL': url})
    assert url not in str(error.value)


def test_custom_proxy_path_is_not_invented_to_be_a_hosted_project():
    validate_supabase_environment({'SUPABASE_URL': 'https://proxy.example/supabase'})


def test_settings_factory_refuses_split_project_before_client_or_network(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://old.supabase.co')
    monkeypatch.setenv('SUPABASE_SERVICE_ROLE_KEY', 'opaque-key')
    monkeypatch.setenv('MORPHEUSWIRE_SUPABASE_URL', 'https://current.supabase.co')
    with pytest.raises(SupabaseConfigurationError):
        SupabaseSettings.from_env()
