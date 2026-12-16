import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { getLocation, writeState } from '../state.js';

test('only known sharing states reach the tool result', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'grid-status-test-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeState(directory, 'session.json', { id: '0123456789abcdef0123456789abcdef', auth_url: 'https://example.org', secret: 'test' });
  const unavailable = { status: 'unavailable', message: 'Could not verify Grid sharing permission.' };
  for (const response of [null, [], 'active', {}, { state: 'active' }, { state: 'active', sharing_enabled: 'true' },
    { state: 'unexpected text', sharing_enabled: true }, { state: { text: 'active' }, sharing_enabled: true },
    { state: ['active'], sharing_enabled: true }]) {
    assert.deepEqual(await getLocation(directory, async () => response), unavailable);
  }
  const status = async response => (await getLocation(directory, async () => response)).status;
  assert.equal(await status({ state: 'approved', sharing_enabled: true }), 'approved');
  assert.equal(await status({ state: 'active', sharing_enabled: false }), 'paused');
  assert.equal(await status({ state: 'active', sharing_enabled: true }), 'waiting_for_location');
  assert.equal(await status({ state: 'revoked', sharing_enabled: false }), 'revoked');
});
