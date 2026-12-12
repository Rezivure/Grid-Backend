import asyncio
import json
import os
from pathlib import Path
import tempfile

from fastapi import HTTPException
import httpx
import pytest

from grid_api.main import authenticate_owner, validate_config
from scripts.configure import configure


def test_setup_generates_separate_private_secrets_and_preserves_existing_installation():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        configure('example.test', 'matrix.example.test', False, root)
        config = json.loads((root / 'runtime/api.json').read_text())
        assert validate_config(config)['agents_enabled'] is False
        synapse = json.loads((root / 'runtime/homeserver.yaml').read_text())
        assert synapse['report_stats'] is False
        assert synapse['default_room_version'] == '11'
        assert synapse['modules'][0]['config']['shared_secret'] == config['policy_secret']
        assert config['policy_secret'] != config['session_secret']
        assert config['server_name'] == 'example.test'
        assert config['public_url'] == 'https://matrix.example.test'
        assert os.stat(root / 'runtime/api.json').st_mode & 0o777 == 0o600
        assert os.stat(root / 'runtime').st_mode & 0o777 == 0o700
        assert os.stat(root / 'runtime/init.sql').st_mode & 0o777 == 0o644
        with pytest.raises(ValueError):
            configure('changed.test', 'changed.test', True, root)
        assert json.loads((root / 'runtime/api.json').read_text()) == config


@pytest.mark.parametrize('name', ['https://example.test', 'x\nreverse_proxy evil', 'a/b', '../x', 'a:443'])
def test_setup_rejects_proxy_configuration_injection(name):
    with tempfile.TemporaryDirectory() as directory, pytest.raises(ValueError):
        configure(name, name, False, Path(directory))


@pytest.mark.parametrize('body,status,expected', [
    ({'user_id': '@alice:example.test', 'device_id': 'PHONE'}, 200, '@alice:example.test'),
    ({'user_id': '@alice:other.test'}, 200, 403),
    ({'user_id': '@grid_agent_abc:example.test'}, 200, 403),
    ({'user_id': '@guest:example.test', 'is_guest': True}, 200, 403),
    ({'user_id': 'alice:example.test'}, 200, 403),
    ({}, 401, 401), ({}, 302, 503), ({}, 500, 503),
])
def test_identity_is_verified_only_against_the_configured_homeserver(body, status, expected):
    def handler(request):
        assert str(request.url) == 'http://synapse:8008/_matrix/client/v3/account/whoami'
        assert request.headers['authorization'] == 'Bearer owner-session'
        return httpx.Response(status, json=body, headers={'Location': 'https://untrusted.test'})

    async def scenario():
        try:
            result = await authenticate_owner('Bearer owner-session', {
                'synapse_url': 'http://synapse:8008', 'server_name': 'example.test',
            }, httpx.MockTransport(handler))
        except HTTPException as error:
            result = error.status_code
        assert result == expected
    asyncio.run(scenario())
