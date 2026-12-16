import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { cryptoLibraryReady, ensureCryptoLibrary, libraryTarget } from '../crypto-library.js';

async function sdk(t, version = '0.7.0') {
  const directory = await mkdtemp(join(tmpdir(), 'grid-crypto-test-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(join(directory, 'package.json'), JSON.stringify({ version }));
  return directory;
}

test('library targets match the Matrix release names', () => {
  assert.equal(libraryTarget('darwin', 'arm64'), 'darwin-arm64');
  assert.equal(libraryTarget('win32', 'x64'), 'win32-x64-msvc');
  assert.equal(libraryTarget('linux', 'arm'), 'linux-arm-gnueabihf');
  assert.equal(libraryTarget('linux', 'x64', () => false), 'linux-x64-gnu');
  assert.equal(libraryTarget('linux', 'x64', () => true), 'linux-x64-musl');
  assert.throws(() => libraryTarget('freebsd', 'x64'), /not available/);
});

test('an installed library is used without a download', async t => {
  const directory = await sdk(t);
  await writeFile(join(directory, 'matrix-sdk-crypto.darwin-arm64.node'), 'installed');
  await ensureCryptoLibrary(join(directory, 'state'), { directory, target: 'darwin-arm64', fetcher: () => { throw new Error('must not fetch'); } });
});

test('a file with the wrong checksum is never installed', async t => {
  const directory = await sdk(t);
  const target = 'linux-x64-gnu';
  await assert.rejects(ensureCryptoLibrary(join(directory, 'state'), { directory, target, fetcher: async url => {
    assert.equal(url, 'https://github.com/matrix-org/matrix-rust-sdk-crypto-nodejs/releases/download/v0.7.0/matrix-sdk-crypto.linux-x64-gnu.node');
    return new Response('unexpected file');
  } }), /checksum/);
  assert.equal(cryptoLibraryReady({ directory, target }), false);
  assert.deepEqual(await readdir(directory), ['package.json'], 'nothing may be saved or left behind');
});

test('failed downloads and other SDK versions are rejected', async t => {
  await assert.rejects(ensureCryptoLibrary(await sdk(t), { directory: await sdk(t), target: 'darwin-x64',
    fetcher: async () => new Response('', { status: 404 }) }), /HTTP 404/);
  await assert.rejects(ensureCryptoLibrary(await sdk(t), { directory: await sdk(t, '0.8.0'), target: 'darwin-x64',
    fetcher: () => { throw new Error('must not fetch'); } }), /needs Matrix encryption library 0\.7\.0/);
});
