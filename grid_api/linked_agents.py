"""Owner-approved Matrix agent devices; only pairing and permission metadata is stored."""

import asyncio
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4
from urllib.parse import quote

import httpx
from authlib.jose import JsonWebEncryption
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, validator


class PairingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @validator('name')
    def valid_name(cls, value):
        value = value.strip()
        if not value or not value.isprintable():
            raise ValueError('Enter a printable agent name.')
        return value


class ClaimRequest(BaseModel):
    secret: str = Field(min_length=43, max_length=128)


class RoomRequest(BaseModel):
    room_id: str = Field(min_length=2, max_length=255, pattern=r'^![^\s]+$')


class SharingRequest(BaseModel):
    sharing_enabled: bool


class SendPolicyRequest(BaseModel):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    room_id: str = Field(min_length=2, max_length=255)
    sender: str = Field(min_length=2, max_length=255)


def public_agent(row):
    return {key: row[key] for key in (
        'id', 'name', 'confirmation_code', 'expires_at', 'agent_user_id',
        'room_id', 'state', 'sharing_enabled', 'created_at',
    )}


class LinkedAgents:
    def __init__(self, pool, synapse_url, domain, admin_token, session_secret, policy_secret, public_url=None):
        self.pool = pool
        self.synapse_url = synapse_url.rstrip('/')
        self.domain = domain
        self.public_url = (public_url or f'https://{domain}').rstrip('/')
        self.admin_token = admin_token
        self.policy_secret = policy_secret.strip()
        # Separate purpose from login JWT signing; only short-lived delivery is stored.
        self.delivery_key = hashlib.sha256(
            b'grid-agent-session\0' + session_secret.strip().encode()).digest()
        self.jwe = JsonWebEncryption()

    async def migrate(self):
        async with self.pool().acquire() as conn, conn.transaction():
            await conn.execute('SELECT pg_advisory_xact_lock(4172025002)')
            await conn.execute(Path(__file__).with_name('migrations')
                               .joinpath('add_linked_agents.sql').read_text())

    async def matrix(self, method, path, body=None, admin=True, token=None, missing_ok=False):
        headers = {'Authorization': f'Bearer {token or self.admin_token}'} if admin or token else {}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.request(method, self.synapse_url + path,
                                                headers=headers, json=body)
        except httpx.RequestError:
            raise HTTPException(502, 'Could not reach the agent account server. Please retry.') from None
        if missing_ok and response.status_code == 404:
            return {}
        if not response.is_success:
            # Synapse responses may contain credentials; never relay or log them.
            raise HTTPException(502, 'Could not update the agent account. Please retry.')
        return response.json()

    def encrypt_session(self, session):
        return self.jwe.serialize_compact(
            {'alg': 'dir', 'enc': 'A256GCM'}, json.dumps(session).encode(),
            self.delivery_key).decode()

    def decrypt_session(self, value):
        return json.loads(self.jwe.deserialize_compact(value, self.delivery_key)['payload'])

    async def row(self, conn, pairing_id, owner=None, secret=None, lock=True):
        row = await conn.fetchrow(
            'SELECT * FROM linked_agents WHERE id = $1' + (' FOR UPDATE' if lock else ''),
            pairing_id.hex)
        if row is None or (owner is not None and row['owner'] != owner):
            raise HTTPException(404, 'Agent not found.')
        if secret is not None and not hmac.compare_digest(
                row['claim_hash'], hashlib.sha256(secret.encode()).hexdigest()):
            raise HTTPException(404, 'Pairing not found.')
        return row

    @staticmethod
    def require_pending(row):
        if row['state'] not in ('pending', 'provisioning', 'approved') or row['expires_at'] <= datetime.now(timezone.utc):
            raise HTTPException(410, 'Pairing expired or already completed. Scan a new code.')

    async def revoke(self, pairing_id, owner, expired_only=False):
        # Commit the denial first: an unavailable Synapse must never restore access.
        async with self.pool().acquire() as conn, conn.transaction():
            row = await self.row(conn, pairing_id, owner=owner)
            if row['state'] == 'revoked':
                return
            if expired_only and row['state'] != 'revoking' and (
                    row['state'] not in ('provisioning', 'approved') or
                    row['expires_at'] > datetime.now(timezone.utc)):
                return
            await conn.execute("UPDATE linked_agents SET state = 'revoking', "
                               "sharing_enabled = FALSE, encrypted_session = NULL WHERE id = $1",
                               row['id'])
        await self.matrix('POST', f"/_synapse/admin/v1/deactivate/{row['agent_user_id']}",
                          {'erase': False}, missing_ok=True)
        async with self.pool().acquire() as conn:
            await conn.execute("UPDATE linked_agents SET state = 'revoked' WHERE id = $1", row['id'])

    async def cleanup(self):
        async with self.pool().acquire() as conn:
            await conn.execute("DELETE FROM linked_agents WHERE state = 'pending' AND expires_at < NOW()")
            rows = await conn.fetch("SELECT id, owner FROM linked_agents WHERE state = 'revoking' "
                                    "OR (state IN ('provisioning', 'approved') AND expires_at < NOW())")
        for row in rows:
            try:
                await self.revoke(UUID(row['id']), row['owner'], expired_only=True)
            except HTTPException:
                pass  # Remains revoking; the next sweep retries.


def install_linked_agents(app, pool, owner_dependency, limiter, *,
                          synapse_url, domain, admin_token, session_secret, policy_secret, public_url=None, enabled=False):
    service = LinkedAgents(pool, synapse_url, domain, admin_token, session_secret, policy_secret, public_url)
    router = APIRouter(prefix='/_grid/v1')

    @app.post('/internal/agent-send-policy', include_in_schema=False)
    async def send_policy(request: Request, body: SendPolicyRequest):
        expected = hashlib.sha256(b'grid-agent-policy\0' + service.policy_secret.encode()).hexdigest()
        if not hmac.compare_digest(request.headers.get('X-Grid-Agent-Policy', ''), expected):
            raise HTTPException(401, 'Unauthorized.')
        async with pool().acquire() as conn:
            row = await conn.fetchrow('SELECT owner, room_id, state, sharing_enabled FROM linked_agents WHERE id=$1', body.id)
        allowed = bool(enabled and row and row['state'] == 'active' and row['sharing_enabled'] and
                       row['room_id'] == body.room_id and body.sender == row["owner"])
        return {'allowed': allowed}

    @router.post('/agent-pairings')
    @limiter.limit('5/minute')
    async def start(request: Request, body: PairingRequest):
        if not enabled:
            raise HTTPException(503, 'New agent pairing is disabled on this server.')
        pairing_id = uuid4().hex
        secret = secrets.token_urlsafe(32)
        code = f'{secrets.randbelow(1000000):06d}'
        expires = datetime.now(timezone.utc) + timedelta(minutes=5)
        async with pool().acquire() as conn:
            await conn.execute(
                'INSERT INTO linked_agents (id, name, claim_hash, confirmation_code, expires_at, agent_user_id) '
                'VALUES ($1, $2, $3, $4, $5, $6)', pairing_id, body.name,
                hashlib.sha256(secret.encode()).hexdigest(), code, expires,
                f'@grid_agent_{pairing_id}:{domain}')
        return {'id': pairing_id, 'secret': secret, 'confirmation_code': code,
                'expires_at': expires, 'qr': f'grid-agent://pair/{pairing_id}'}

    @router.get('/agent-pairings/{pairing_id}')
    @limiter.limit('30/minute')
    async def preview(request: Request, pairing_id: UUID, owner: str = Depends(owner_dependency)):
        async with pool().acquire() as conn:
            row = await service.row(conn, pairing_id, lock=False)
            if row['owner'] is not None and row['owner'] != owner:
                raise HTTPException(404, 'Pairing not found.')
            service.require_pending(row)
            return public_agent(row)

    @router.post('/agent-pairings/{pairing_id}/approve')
    @limiter.limit('5/minute')
    async def approve(request: Request, pairing_id: UUID, owner: str = Depends(owner_dependency)):
        if not enabled:
            raise HTTPException(503, 'New agent pairing is disabled on this server.')
        capability = await service.matrix('GET', '/_synapse/client/grid-agent-policy')
        if capability.get('version') != 1:
            raise HTTPException(503, 'This server must enable agent room protection before linking agents.')
        async with pool().acquire() as conn, conn.transaction():
            # Serialize the owner's approvals too, so concurrent requests cannot bypass the limit.
            await conn.execute('SELECT pg_advisory_xact_lock(hashtextextended($1, 0))', 'agents:' + owner)
            row = await service.row(conn, pairing_id)
            service.require_pending(row)
            if row['owner'] is not None and row['owner'] != owner:
                raise HTTPException(404, 'Pairing not found.')
            if row['state'] == 'approved':
                return public_agent(row)
            count = await conn.fetchval("SELECT COUNT(*) FROM linked_agents WHERE owner = $1 "
                                        "AND state != 'revoked'", owner)
            if count >= 10 and row['owner'] is None:
                raise HTTPException(409, 'Remove an existing agent before linking another.')
            if row['state'] == 'pending':
                user_path = '/_synapse/admin/v2/users/' + quote(row['agent_user_id'], safe='')
                if await service.matrix('GET', user_path, missing_ok=True):
                    raise HTTPException(409, 'This agent account identifier is already in use. Scan a new code.')
            # Reserve ownership durably before touching Synapse. A crash can be
            # retried or swept without leaving an untracked bot account behind.
            await conn.execute("UPDATE linked_agents SET owner = $2, state = 'provisioning' WHERE id = $1",
                               row['id'], owner)
        async with pool().acquire() as conn, conn.transaction():
            row = await service.row(conn, pairing_id, owner=owner)
            service.require_pending(row)
            if row['state'] == 'approved':
                return public_agent(row)
            user_path = '/_synapse/admin/v2/users/' + quote(row['agent_user_id'], safe='')
            existing = await service.matrix('GET', user_path, missing_ok=True)
            if existing:
                raise HTTPException(409, 'Agent setup was interrupted. Remove this pairing and scan a new code.')
            password = secrets.token_urlsafe(48)
            await service.matrix('PUT', user_path, {
                'password': password, 'admin': False, 'displayname': row['name'],
            })
            # A normal login creates the device needed for end-to-end encryption.
            session = await service.matrix('POST', '/_matrix/client/v3/login', {
                'type': 'm.login.password',
                'identifier': {'type': 'm.id.user', 'user': row['agent_user_id']},
                'password': password, 'device_id': 'GRID_AGENT_' + row['id'],
                'initial_device_display_name': row['name'],
            }, admin=False)
            if (session.get('user_id') != row['agent_user_id'] or
                    not session.get('access_token') or not session.get('device_id')):
                raise HTTPException(502, 'Agent login did not return an encryption device.')
            # Erase the bootstrap password; only this device session is delivered.
            await service.matrix('PUT', user_path, {
                'password': secrets.token_urlsafe(48), 'logout_devices': False,
            })
            delivery = {key: session[key] for key in ('access_token', 'device_id', 'user_id')}
            await conn.execute(
                "UPDATE linked_agents SET state='approved', encrypted_session=$2 WHERE id=$1",
                row['id'], service.encrypt_session(delivery))
            return public_agent(await service.row(conn, pairing_id))

    @router.put('/agents/{pairing_id}/room')
    async def bind_room(pairing_id: UUID, body: RoomRequest, owner: str = Depends(owner_dependency)):
        if not enabled:
            raise HTTPException(503, 'Agent pairing is disabled on this server.')
        async with pool().acquire() as conn, conn.transaction():
            row = await service.row(conn, pairing_id, owner=owner)
            service.require_pending(row)
            if row['state'] != 'approved' or (row['room_id'] and row['room_id'] != body.room_id):
                raise HTTPException(409, 'This pairing cannot change rooms.')
            await conn.execute('UPDATE linked_agents SET room_id = $2 WHERE id = $1', row['id'], body.room_id)
            return public_agent(await service.row(conn, pairing_id))

    @router.post('/agent-pairings/{pairing_id}/claim')
    @limiter.limit('30/minute')
    async def claim(request: Request, pairing_id: UUID, body: ClaimRequest):
        if not enabled:
            raise HTTPException(503, 'Agent pairing is disabled on this server.')
        async with pool().acquire() as conn, conn.transaction():
            row = await service.row(conn, pairing_id, secret=body.secret)
            service.require_pending(row)
            if row['state'] in ('pending', 'provisioning') or not row['room_id']:
                return {'status': 'pending'}
            if not row['encrypted_session']:
                raise HTTPException(409, 'Finish approving this pairing first.')
            session = service.decrypt_session(row['encrypted_session'])
            result = {'status': 'approved', 'id': row['id'], 'room_id': row['room_id'],
                      'owner_user_id': row['owner'], 'homeserver': service.public_url, **session}
            return result

    @router.post('/agent-pairings/{pairing_id}/complete')
    async def complete(pairing_id: UUID, body: ClaimRequest):
        if not enabled:
            raise HTTPException(503, 'Agent pairing is disabled on this server.')
        async with pool().acquire() as conn, conn.transaction():
            row = await service.row(conn, pairing_id, secret=body.secret)
            if row['state'] == 'active':
                return {'status': 'active'}
            service.require_pending(row)
            if not row['encrypted_session'] or not row['room_id']:
                raise HTTPException(409, 'Finish account and room setup first.')
            session = service.decrypt_session(row['encrypted_session'])
            token = session['access_token']
            room_path = '/_matrix/client/v3/rooms/' + quote(row['room_id'], safe='')
            members = await service.matrix('GET', room_path + '/joined_members', token=token)
            marker = await service.matrix('GET', room_path + '/state/app.mygrid.agent/', token=token)
            encryption = await service.matrix('GET', room_path + '/state/m.room.encryption/', token=token)
            if (set(members.get('joined', {})) != {row['owner'], row['agent_user_id']} or
                    marker != {'id': row['id'], 'owner': row['owner'], 'agent_user_id': row['agent_user_id']} or
                    encryption.get('algorithm') != 'm.megolm.v1.aes-sha2'):
                raise HTTPException(409, 'Join the approved encrypted direct room first.')
            await conn.execute("UPDATE linked_agents SET state = 'active', sharing_enabled = TRUE, "
                               "encrypted_session = NULL WHERE id = $1", row['id'])
            return {'status': 'active'}

    @router.get('/agents')
    async def list_agents(owner: str = Depends(owner_dependency)):
        async with pool().acquire() as conn:
            rows = await conn.fetch("SELECT * FROM linked_agents WHERE owner = $1 AND state != 'revoked' "
                                    "ORDER BY created_at DESC", owner)
        return {'agents': [public_agent(row) for row in rows]}

    @router.patch('/agents/{pairing_id}')
    async def sharing(pairing_id: UUID, body: SharingRequest, owner: str = Depends(owner_dependency)):
        async with pool().acquire() as conn, conn.transaction():
            row = await service.row(conn, pairing_id, owner=owner)
            if row['state'] != 'active':
                raise HTTPException(409, 'Agent is not active.')
            await conn.execute('UPDATE linked_agents SET sharing_enabled = $2 WHERE id = $1',
                               row['id'], body.sharing_enabled)
            return public_agent(await service.row(conn, pairing_id))

    @router.post('/agents/{pairing_id}/status')
    async def status(pairing_id: UUID, body: ClaimRequest):
        async with pool().acquire() as conn:
            row = await service.row(conn, pairing_id, secret=body.secret, lock=False)
            return {'state': row['state'], 'sharing_enabled': enabled and row['sharing_enabled']}

    @router.delete('/agents/{pairing_id}')
    async def remove(pairing_id: UUID, owner: str = Depends(owner_dependency)):
        await service.revoke(pairing_id, owner)
        return {'status': 'revoked'}

    app.include_router(router)
    cleanup_task: Optional[asyncio.Task] = None

    async def sweep():
        while True:
            try:
                await service.cleanup()
            except Exception:
                # Keep revocation retries alive through temporary database failures.
                import logging
                logging.getLogger('uvicorn.error').warning('Linked-agent cleanup failed; will retry.')
            await asyncio.sleep(60)

    @app.on_event('startup')
    async def start_agents():
        nonlocal cleanup_task
        await service.migrate()
        cleanup_task = asyncio.create_task(sweep())

    @app.on_event('shutdown')
    async def stop_agents():
        if cleanup_task:
            cleanup_task.cancel()
            try:
                await cleanup_task
            except asyncio.CancelledError:
                pass

    return service
