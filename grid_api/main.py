"""Standalone Grid API. Configuration belongs to one homeserver installation."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import asyncpg
import httpx
from fastapi import FastAPI, Header, HTTPException
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from grid_api.linked_agents import install_linked_agents


def validate_config(config):
    for key in ('session_secret', 'policy_secret'):
        if len(config.get(key, '')) < 32:
            raise ValueError(f'{key} must contain at least 32 random characters.')
    public = urlsplit(config['public_url'])
    if (public.scheme != 'https' or not public.netloc or public.username or
            public.password or public.query or public.fragment or public.path not in ('', '/')):
        raise ValueError('public_url must be an HTTPS origin without credentials or a path.')
    internal = urlsplit(config['synapse_url'])
    if internal.scheme not in ('http', 'https') or not internal.netloc or internal.username:
        raise ValueError('synapse_url must be a trusted internal HTTP(S) endpoint.')
    if not config.get('server_name') or any(c in config['server_name'] for c in '/@ \n'):
        raise ValueError('Set the immutable Matrix server_name.')
    if not isinstance(config.get('agents_enabled', False), bool):
        raise ValueError('agents_enabled must be a JSON boolean.')
    return config


async def authenticate_owner(authorization, config, http_client=None):
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(401, 'Sign in to your Matrix account.')
    try:
        async with httpx.AsyncClient(timeout=10, transport=http_client, follow_redirects=False) as client:
            response = await client.get(
                config['synapse_url'].rstrip('/') + '/_matrix/client/v3/account/whoami',
                headers={'Authorization': authorization})
    except httpx.RequestError:
        raise HTTPException(503, 'Could not verify your Matrix session.') from None
    if response.status_code in (401, 403):
        raise HTTPException(401, 'Your Matrix session is no longer valid.')
    if response.status_code != 200:
        raise HTTPException(503, 'Could not verify your Matrix session.')
    try:
        body = response.json()
        user = body['user_id']
        if not isinstance(user, str):
            raise ValueError()
        localpart, domain = user[1:].split(':', 1)
        if (not user.startswith('@') or not localpart or domain != config['server_name'] or
                body.get('is_guest') or localpart.startswith('grid_agent_')):
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise HTTPException(403, 'Use a non-guest account on this homeserver.') from None
    return user


def create_app(config):
    config = validate_config(config)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    limiter = Limiter(key_func=get_remote_address)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    pool = None

    async def owner(authorization: str | None = Header(default=None)):
        return await authenticate_owner(authorization, config)

    @app.on_event('startup')
    async def startup():
        nonlocal pool
        pool = await asyncpg.create_pool(config['database_url'], min_size=1, max_size=10)
        admin_file = config.get('admin_token_file')
        service.admin_token = Path(admin_file).read_text().strip() if admin_file else config['admin_token']
        if not service.admin_token:
            raise ValueError('Run the bootstrap step to configure the service account.')

    service = install_linked_agents(
        app, lambda: pool, owner, limiter,
        synapse_url=config['synapse_url'], domain=config['server_name'],
        public_url=config['public_url'], admin_token='',
        session_secret=config['session_secret'], policy_secret=config['policy_secret'],
        enabled=config.get('agents_enabled', False))

    @app.on_event('shutdown')
    async def shutdown():
        if pool:
            await pool.close()

    @app.get('/healthz')
    async def health():
        await pool.fetchval('SELECT 1')
        return {'status': 'ok'}

    @app.get('/_grid/v1/capabilities')
    async def capabilities():
        return {'version': 1, 'server_name': config['server_name'],
                'modules': {'agents': {'version': 1, 'enabled': config.get('agents_enabled', False)}}}

    return app


def app_factory():
    path = os.environ.get('GRID_CONFIG', '/config/api.json')
    return create_app(json.loads(Path(path).read_text()))
