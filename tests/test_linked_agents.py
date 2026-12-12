"""Real PostgreSQL transaction tests; Synapse alone is replaced with a fake.

Run with GRID_AGENT_TEST_DATABASE_URL pointing at a disposable PostgreSQL DB.
Each test uses and drops its own schema, never the app's public schema.
"""
import asyncio
import os
import hashlib
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address

from grid_api.linked_agents import install_linked_agents

DATABASE = os.getenv('GRID_AGENT_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not DATABASE, reason='requires isolated PostgreSQL')


@asynccontextmanager
async def harness(enabled=True):
    schema = 'agents_test_' + uuid4().hex
    bootstrap = await asyncpg.connect(DATABASE)
    await bootstrap.execute(f'CREATE SCHEMA {schema}')
    pool = await asyncpg.create_pool(DATABASE, server_settings={'search_path': schema})
    app = FastAPI()

    async def owner(authorization: str = Header()):
        if authorization not in ('Bearer alice', 'Bearer bob'):
            raise HTTPException(401)
        return '@' + authorization.split()[1] + ':example.test'

    service = install_linked_agents(app, lambda: pool, owner,
                                   Limiter(key_func=get_remote_address, enabled=False),
                                   synapse_url='https://matrix.example.test', domain='example.test',
                                   admin_token='admin-only', session_secret='session-secret-32-characters-or-more', policy_secret='test-secret-32-characters-or-more', enabled=enabled)
    await service.migrate()
    calls, settings = [], {'fail_create': False, 'fail_revoke': False, 'extra_member': False, 'policy_version': 1}

    async def matrix(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        if path == '/_synapse/client/grid-agent-policy':
            return {'version': settings['policy_version']}
        if '/deactivate/' in path:
            if settings['fail_revoke']: raise HTTPException(502)
            return {}
        if '/admin/v2/users/' in path:
            if method == 'GET': return {'name': 'existing'} if settings.get('existing_user') else {}
            if settings['fail_create']: raise HTTPException(502)
            return {}
        if path.endswith('/login'):
            agent_id = body['device_id'].removeprefix('GRID_AGENT_')
            return {'user_id': f'@grid_agent_{agent_id}:example.test',
                    'device_id': body['device_id'], 'access_token': 'bot-token-' + agent_id}
        agent_id = kwargs['token'].removeprefix('bot-token-')
        if path.endswith('/joined_members'):
            members = {'@alice:example.test': {}, f'@grid_agent_{agent_id}:example.test': {}}
            if settings['extra_member']: members['@mallory:example.test'] = {}
            return {'joined': members}
        if path.endswith('/state/app.mygrid.agent/'):
            return {'id': agent_id, 'owner': '@alice:example.test',
                    'agent_user_id': f'@grid_agent_{agent_id}:example.test'}
        if path.endswith('/state/m.room.encryption/'):
            return {'algorithm': 'm.megolm.v1.aes-sha2'}
        raise AssertionError(path)

    service.matrix = matrix
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        try:
            yield client, service, pool, calls, settings
        finally:
            await pool.close()
            await bootstrap.execute(f'DROP SCHEMA {schema} CASCADE')
            await bootstrap.close()


ALICE = {'Authorization': 'Bearer alice'}
BOB = {'Authorization': 'Bearer bob'}


async def begin(client):
    response = await client.post('/_grid/v1/agent-pairings', json={'name': 'Home agent'})
    assert response.status_code == 200, response.text
    return response.json()


async def enroll(client, pairing):
    pid = pairing['id']
    assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/approve', headers=ALICE)).status_code == 200
    assert (await client.put(f'/_grid/v1/agents/{pid}/room', headers=ALICE, json={'room_id': '!private:example.test'})).status_code == 200
    response = await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json={'secret': pairing['secret']})
    assert response.status_code == 200, response.text
    return response.json()


def test_pairing_secrets_ownership_and_idempotent_claim():
    async def scenario():
        async with harness() as (client, service, pool, calls, _):
            p = await begin(client)
            pid, secret = p['id'], {'secret': p['secret']}
            assert p['secret'] not in p['qr'] and p['confirmation_code'] not in p['qr']
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json=secret)).json() == {'status': 'pending'}
            assert not calls  # No Matrix account before in-app approval.
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json={'secret': 'x' * 43})).status_code == 404
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/approve')).status_code == 422
            session = await enroll(client, p)
            assert session['access_token'].startswith('bot-token-')
            assert session['user_id'] != '@alice:example.test'
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json=secret)).json() == session
            assert sum(path.endswith('/login') for _, path, _, _ in calls) == 1
            row = await pool.fetchrow('SELECT * FROM linked_agents WHERE id=$1', pid)
            assert row['claim_hash'] != p['secret']
            assert session['access_token'] not in row['encrypted_session']
            for method, path, data in [('GET', f'/_grid/v1/agent-pairings/{pid}', None),
                                       ('POST', f'/_grid/v1/agent-pairings/{pid}/approve', None),
                                       ('PUT', f'/_grid/v1/agents/{pid}/room', {'room_id': '!other:test'}),
                                       ('PATCH', f'/_grid/v1/agents/{pid}', {'sharing_enabled': False}),
                                       ('DELETE', f'/_grid/v1/agents/{pid}', None)]:
                assert (await client.request(method, path, headers=BOB, json=data)).status_code == 404
            assert (await client.put(f'/_grid/v1/agents/{pid}/room', headers=ALICE, json={'room_id': '!other:test'})).status_code == 409
            listed = (await client.get('/_grid/v1/agents', headers=ALICE)).json()
            assert 'encrypted_session' not in str(listed) and 'claim_hash' not in str(listed)
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/complete', json=secret)).status_code == 200
            policy = {'id': pid, 'room_id': '!private:example.test', 'sender': '@alice:example.test'}
            policy_headers = {'X-Grid-Agent-Policy': hashlib.sha256(
                b'grid-agent-policy\0test-secret-32-characters-or-more').hexdigest()}
            assert (await client.post('/internal/agent-send-policy', json=policy)).status_code == 401
            assert (await client.post('/internal/agent-send-policy', json=policy, headers=policy_headers)).json() == {'allowed': True}
            assert (await client.post('/internal/agent-send-policy', json={**policy, 'sender': '@bob:example.test'}, headers=policy_headers)).json() == {'allowed': False}
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/complete', json=secret)).status_code == 200
            assert await pool.fetchval('SELECT encrypted_session FROM linked_agents WHERE id=$1', pid) is None
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json=secret)).status_code == 410
            assert (await client.patch(f'/_grid/v1/agents/{pid}', headers=ALICE, json={'sharing_enabled': False})).status_code == 200
            assert (await client.post(f'/_grid/v1/agents/{pid}/status', json=secret)).json()['sharing_enabled'] is False
            assert (await client.post('/internal/agent-send-policy', json=policy, headers=policy_headers)).json() == {'allowed': False}
    asyncio.run(scenario())


def test_room_validation_expiry_and_failed_provisioning_cleanup():
    async def scenario():
        async with harness() as (client, service, pool, calls, settings):
            p = await begin(client)
            pid, secret = p['id'], {'secret': p['secret']}
            settings['fail_create'] = True
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/approve', headers=ALICE)).status_code == 502
            assert await pool.fetchval('SELECT state FROM linked_agents WHERE id=$1', pid) == 'provisioning'
            settings['fail_create'] = False
            await enroll(client, p)
            settings['extra_member'] = True
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/complete', json=secret)).status_code == 409
            await pool.execute("UPDATE linked_agents SET expires_at=NOW()-INTERVAL '1 second' WHERE id=$1", pid)
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/claim', json=secret)).status_code == 410
            await service.cleanup()
            assert (await client.post(f'/_grid/v1/agents/{pid}/status', json=secret)).json()['state'] == 'revoked'
            assert any('/deactivate/' in path for _, path, _, _ in calls)
    asyncio.run(scenario())


def test_failed_revocation_denies_access_and_retries():
    async def scenario():
        async with harness() as (client, service, pool, calls, settings):
            p = await begin(client)
            pid, secret = p['id'], {'secret': p['secret']}
            await enroll(client, p)
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/complete', json=secret)).status_code == 200
            # A cleanup query selected this row just before activation. Recheck
            # state under lock so the stale sweep cannot revoke a completed link.
            await service.revoke(UUID(pid), '@alice:example.test', expired_only=True)
            assert not any('/deactivate/' in path for _, path, _, _ in calls)
            settings['fail_revoke'] = True
            assert (await client.delete(f'/_grid/v1/agents/{pid}', headers=ALICE)).status_code == 502
            assert (await client.post(f'/_grid/v1/agents/{pid}/status', json=secret)).json() == {
                'state': 'revoking', 'sharing_enabled': False}
            assert (await client.post(f'/_grid/v1/agent-pairings/{pid}/complete', json=secret)).status_code == 410
            settings['fail_revoke'] = False
            await service.cleanup()
            assert (await client.delete(f'/_grid/v1/agents/{pid}', headers=ALICE)).status_code == 200
            assert (await client.get('/_grid/v1/agents', headers=ALICE)).json() == {'agents': []}
    asyncio.run(scenario())


def test_concurrent_approvals_cannot_exceed_owner_limit_or_steal_pairing():
    async def scenario():
        async with harness() as (client, _, pool, _, _):
            pairings = [await begin(client) for _ in range(11)]
            responses = await asyncio.gather(*(client.post(
                f'/_grid/v1/agent-pairings/{p["id"]}/approve', headers=ALICE) for p in pairings))
            assert sorted(r.status_code for r in responses) == [200] * 10 + [409]
            p = await begin(client)
            responses = await asyncio.gather(*(client.post(
                f'/_grid/v1/agent-pairings/{p["id"]}/approve', headers=BOB) for _ in range(2)))
            assert [r.status_code for r in responses] == [200, 200]
            assert await pool.fetchval('SELECT owner FROM linked_agents WHERE id=$1', p['id']) == '@bob:example.test'
    asyncio.run(scenario())


def test_enrollment_requires_explicit_enablement_and_synapse_protection():
    async def scenario():
        async with harness(enabled=False) as (client, _, pool, calls, _):
            assert (await client.post('/_grid/v1/agent-pairings', json={'name': 'Agent'})).status_code == 503
            assert await pool.fetchval('SELECT COUNT(*) FROM linked_agents') == 0
            assert not calls
        async with harness() as (client, _, pool, calls, settings):
            p = await begin(client)
            settings['policy_version'] = 0
            assert (await client.post(f'/_grid/v1/agent-pairings/{p["id"]}/approve', headers=ALICE)).status_code == 503
            assert await pool.fetchval('SELECT owner FROM linked_agents WHERE id=$1', p['id']) is None
            assert not any('/admin/v2/users/' in path for _, path, _, _ in calls)
    asyncio.run(scenario())


def test_operator_off_denies_existing_sends_but_retains_owner_removal():
    async def scenario():
        async with harness(enabled=False) as (client, _, pool, _, _):
            pid = uuid4().hex
            secret = 'test-only-claim-secret-with-at-least-43-characters'
            await pool.execute("INSERT INTO linked_agents (id,name,claim_hash,confirmation_code,expires_at,"
                               "owner,agent_user_id,room_id,state,sharing_enabled) "
                               "VALUES ($1,'Agent',$2,'123456',NOW()+INTERVAL '5 minutes',"
                               "'@alice:example.test',$3,'!private:example.test','active',TRUE)",
                               pid, hashlib.sha256(secret.encode()).hexdigest(), f'@grid_agent_{pid}:example.test')
            headers = {'X-Grid-Agent-Policy': hashlib.sha256(
                b'grid-agent-policy\0test-secret-32-characters-or-more').hexdigest()}
            result = await client.post('/internal/agent-send-policy', headers=headers, json={
                'id': pid, 'sender': '@alice:example.test', 'room_id': '!private:example.test'})
            assert result.json() == {'allowed': False}
            result = await client.post(f'/_grid/v1/agents/{pid}/status', json={'secret': secret})
            assert result.json()['sharing_enabled'] is False
            assert (await client.get('/_grid/v1/agents', headers=ALICE)).status_code == 200
            assert (await client.delete(f'/_grid/v1/agents/{pid}', headers=ALICE)).status_code == 200
    asyncio.run(scenario())


def test_existing_accounts_are_never_overwritten_or_reserved_for_cleanup():
    async def scenario():
        async with harness() as (client, service, pool, calls, settings):
            p = await begin(client)
            settings['existing_user'] = True
            result = await client.post(f'/_grid/v1/agent-pairings/{p["id"]}/approve', headers=ALICE)
            assert result.status_code == 409
            assert await pool.fetchval('SELECT owner FROM linked_agents WHERE id=$1', p['id']) is None
            await service.cleanup()
            assert not any(method == 'PUT' or '/deactivate/' in path for method, path, _, _ in calls)
    asyncio.run(scenario())
