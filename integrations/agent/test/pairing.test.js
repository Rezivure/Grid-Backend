import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, readdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { getLocation, parseClaim, parsePairing, readSession, writeState } from '../state.js';

const id = '0123456789abcdef0123456789abcdef';
const pairing = { id, secret: 'private', confirmation_code: '012345', expires_at: '2026-12-10T12:00:00.123456+00:00' };
const claim = { status: 'approved', id, room_id: '!room:test', owner_user_id: '@alice:test', homeserver: 'https://matrix.test',
  user_id: `@grid_agent_${id}:test`, access_token: 'token', device_id: 'GRID_AGENT' };
const otherIds = ['../target', '/tmp/target', '..\\\\target', '', id.toUpperCase(), `${id}\n`, `${id}/..`, [id], null, 'f'.repeat(31)];

test('pairing details keep only the expected values', () => {
  assert.deepEqual(parsePairing({ ...pairing, qr: 'other text', extra: 'other text' }),
    { ...pairing, expires_at: '2026-12-10T12:00:00.123Z', qr: `grid-agent://pair/${id}` });
  for (const changed of [...otherIds.map(value => ({ id: value })), { secret: '' }, { secret: 1 },
    { confirmation_code: 123456 }, { confirmation_code: '12345 text' }, { expires_at: 'later' }]) {
    assert.throws(() => parsePairing({ ...pairing, ...changed }), /invalid pairing details/);
  }
  assert.throws(() => parsePairing(null), /invalid pairing details/);
});

test('an approval must belong to this pairing and is copied field by field', () => {
  assert.equal(parseClaim({ status: 'pending' }, pairing), null);
  const { status, ...expected } = claim;
  assert.deepEqual(parseClaim({ ...claim, auth_url: 'https://other.test', extra: 1 }, pairing), expected);
  for (const changed of [...otherIds.map(value => ({ id: value })), { id: 'f'.repeat(32) }, { status: 'other' },
    { room_id: 'room' }, { owner_user_id: 'alice' }, { user_id: null }, { access_token: '' }, { device_id: {} }]) {
    assert.throws(() => parseClaim({ ...claim, ...changed }, pairing), /invalid approval/);
  }
  assert.throws(() => parseClaim({ ...claim, homeserver: 'http://matrix.test' }, pairing), /HTTPS/);
});

test('a saved session with an unexpected ID is rejected before use', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'grid-session-test-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  for (const value of otherIds) {
    await writeState(directory, 'session.json', { ...claim, id: value, secret: 'private', auth_url: 'https://auth.test' });
    await assert.rejects(readSession(directory), /private state/);
    await assert.rejects(getLocation(directory, () => { throw new Error('must not be called'); }), /private state/);
  }
  assert.deepEqual(await readdir(directory), ['session.json']);
});
