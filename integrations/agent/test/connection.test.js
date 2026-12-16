import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, readdir, rm } from 'node:fs/promises';
import { readFileSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { connect } from '../connection.js';

for (const failure of ['expired', 'claim failed']) {
  test(`pairing shows a private QR image immediately and cleans it after ${failure}`, async () => {
    const directory = await mkdtemp(join(tmpdir(), 'grid-qr-test-'));
    const originalFetch = globalThis.fetch;
    const pairing = { id: '0123456789abcdef0123456789abcdef', qr: 'unused server text',
      confirmation_code: '123456', secret: 'must-never-be-output',
      expires_at: new Date(Date.now() + (failure === 'expired' ? -1000 : 60000)).toISOString() };
    globalThis.fetch = async url => url.endsWith('/agent-pairings')
      ? new Response(JSON.stringify(pairing)) : new Response('', { status: 503 });
    let imageShown = false;
    try {
      await assert.rejects(connect(directory, 'https://grid.test', 'Test', text => {
        assert.ok(!text.includes(pairing.secret));
        const path = text.match(/^QR image: (.+)$/m)?.[1];
        if (!path) return;
        imageShown = true;
        assert.deepEqual([...readFileSync(path).subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10]);
        assert.equal(statSync(path).mode & 0o777, 0o600);
        assert.equal(statSync(directory).mode & 0o777, 0o700);
        assert.ok(text.includes(pairing.confirmation_code));
        assert.ok(text.includes(pairing.expires_at));
        assert.ok(text.includes(`grid-agent://pair/${pairing.id}`));
        assert.ok(!text.includes(pairing.qr));
      }), failure === 'expired' ? /Pairing expired before approval\. Run connect again/ : /503/);
      assert.ok(imageShown);
      assert.deepEqual(await readdir(directory), []);
    } finally {
      globalThis.fetch = originalFetch;
      await rm(directory, { recursive: true, force: true });
    }
  });
}
