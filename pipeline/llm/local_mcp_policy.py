"""Run-scoped MCP isolation. Never edits the user's CLI configuration."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit


def validate_mcp_config(value):
    """Reject remote transports, including URLs hidden in stdio bridge args."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in {'url', 'serverurl', 'endpoint'}:
                parsed = urlsplit(str(child))
                if (parsed.scheme not in {'http', 'https'} or
                        parsed.hostname not in {'127.0.0.1', 'localhost', '::1'} or
                        parsed.username or parsed.password):
                    raise PermissionError('Cloud MCP URL is forbidden in the local app runtime')
            validate_mcp_config(child)
    elif isinstance(value, list):
        for child in value:
            validate_mcp_config(child)
    elif isinstance(value, str):
        for url in re.findall(r'(?:https?|wss?)://[^\s\"\x27,}]+', value, re.I):
            if urlsplit(url).hostname not in {'127.0.0.1', 'localhost', '::1'}:
                raise PermissionError('Cloud MCP URL is forbidden in the local app runtime')


def isolate_mcp_args(provider, supplied_args):
    # Canonicalize spellings before inspecting or forwarding configuration.
    args = []
    for arg in supplied_args:
        if arg.startswith('--config='):
            args.extend(['--config', arg.split('=', 1)[1]])
        elif arg.startswith('--mcp-config='):
            args.extend(['--mcp-config', arg.split('=', 1)[1]])
        elif provider == 'codex' and arg.startswith('-c') and not arg.startswith('--') and len(arg) > 2:
            args.extend(['-c', arg[2:]])
        else:
            args.append(arg)
    if provider == 'codex':
        # Reset before the caller's project-only registration. The ignore flag
        # excludes global/project configuration; plugins are disabled separately.
        for index, arg in enumerate(args):
            if arg in {'-c', '--config'} and index + 1 < len(args):
                setting = args[index + 1]
                import tomllib
                try:
                    config = tomllib.loads(setting)
                except ValueError:
                    raise PermissionError('CLI config must be valid TOML before launch') from None
                validate_mcp_config(config.get('mcp_servers', {}))
        args = [arg for arg in args if arg not in {'--ignore-user-config', '--ignore-rules'}]
        return ['--ignore-user-config', '--ignore-rules', '-c', 'mcp_servers={}', *args]
    if provider == 'claude':
        configs = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == '--mcp-config']
        for config in configs:
            try:
                parsed = json.loads(config)
            except ValueError:
                raise PermissionError('MCP config must be inline and validated before CLI launch') from None
            validate_mcp_config(parsed)
        if not configs:
            args += ['--mcp-config', '{"mcpServers":{}}']
        flags = ['--strict-mcp-config', '--safe-mode', '--restricted']
        return [*[arg for arg in args if arg not in flags], *flags]
    raise PermissionError(f'{provider} has no verified run-scoped MCP isolation policy; local runtime launch refused')
