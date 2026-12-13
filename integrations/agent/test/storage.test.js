import { test } from 'node:test';
import assert from 'node:assert/strict';
import { chmod, mkdir, mkdtemp, readdir, rm, stat, symlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { privateCryptoStore, removeOldCryptoStores, runWorker } from '../worker.js';
import { SimpleFsStorageProvider, RustSdkCryptoStorageProvider } from '@vector-im/matrix-bot-sdk';

async function checkModes(path) {
  const entry = await stat(path);
  assert.equal(entry.mode & 0o777, entry.isDirectory() ? 0o700 : 0o600);
  if (entry.isDirectory()) {
    for (const name of await readdir(path)) await checkModes(join(path, name));
  }
}

test('retired crypto cleanup preserves the active pairing and unrelated files', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'grid-retired-crypto-'));
  const oldId = 'a'.repeat(32), activeId = 'b'.repeat(32);
  try {
    for (const name of [oldId, activeId, 'unrelated']) {
      await mkdir(join(directory, name));
      await writeFile(join(directory, name, 'keep'), 'fixture');
    }
    await symlink(join(directory, 'unrelated'), join(directory, 'c'.repeat(32)));
    await removeOldCryptoStores(directory, activeId);
    await assert.rejects(stat(join(directory, oldId)), { code: 'ENOENT' });
    assert.ok((await stat(join(directory, activeId, 'keep'))).isFile());
    assert.ok((await stat(join(directory, 'unrelated', 'keep'))).isFile());
    await removeOldCryptoStores(directory, null);
    await assert.rejects(stat(join(directory, activeId)), { code: 'ENOENT' });
  } finally { await rm(directory, { recursive: true, force: true }); }
});

test('worker restricts SDK-created files without changing the importing host umask', async () => {
  const previous = process.umask(0o022);
  const directory = await mkdtemp(join(tmpdir(), 'grid-crypto-test-'));
  try {
    // Importing the worker above must not change the agent host process.
    await import('../worker.js?host-import');
    assert.equal(process.umask(), 0o022);
    // Stop before networking; worker startup must set the umask first.
    const invalid = join(directory, 'not-a-directory');
    await writeFile(invalid, 'fixture');
    await assert.rejects(runWorker(invalid));
    assert.equal(process.umask(), 0o077);
    const store = join(directory, 'store');
    await privateCryptoStore(store);
    const sync = new SimpleFsStorageProvider(join(store, 'sync.json'));
    sync.setSyncToken('fixture-token');
    const crypto = new RustSdkCryptoStorageProvider(join(store, 'crypto'), 0);
    await crypto.setDeviceId('FIXTURE');
    // Also verify SDK rewrites retain private modes.
    sync.setSyncToken('new-fixture-token');
    await checkModes(store);
  } finally {
    process.umask(previous);
    await rm(directory, { recursive: true, force: true });
  }
});

test('repairs existing SDK storage, preserving content and rejecting symlinks', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'grid-crypto-test-'));
  try {
    const store = join(directory, 'store');
    await mkdir(join(store, 'crypto'), { recursive: true });
    await writeFile(join(store, 'sync.json'), '{}');
    await writeFile(join(store, 'crypto', 'database'), 'fixture');
    await chmod(join(store, 'crypto'), 0o755);
    await chmod(join(store, 'sync.json'), 0o644);
    await chmod(join(store, 'crypto', 'database'), 0o644);
    await privateCryptoStore(store);
    await checkModes(store);
    const outside = join(directory, 'outside');
    await writeFile(outside, 'fixture');
    await chmod(outside, 0o644);
    await symlink(outside, join(store, 'link'));
    await assert.rejects(privateCryptoStore(store), /Unexpected entry/);
    assert.equal((await stat(outside)).mode & 0o777, 0o644);
    const linkedRoot = join(directory, 'linked-root');
    await symlink(store, linkedRoot);
    await assert.rejects(privateCryptoStore(linkedRoot), /Invalid Grid/);
  } finally { await rm(directory, { recursive: true, force: true }); }
});
