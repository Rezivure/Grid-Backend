// Run against the packaged connector and an installed, current OpenClaw CLI.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const [pluginPath, cliPath] = process.argv.slice(2);
assert.ok(pluginPath && cliPath, 'Pass the unpacked plugin directory and OpenClaw CLI path');
const profile = await mkdtemp(join(tmpdir(), 'grid-openclaw-install-'));
const fixture = fileURLToPath(new URL('./fixtures/openclaw-pairing.js', import.meta.url));
const env = { ...process.env, OPENCLAW_STATE_DIR: profile,
  OPENCLAW_CONFIG_PATH: join(profile, 'openclaw.json'), NO_COLOR: '1' };
function run(args, { fixturePairing = false, expected = 0 } = {}) {
  const result = spawnSync(process.execPath,
    [...(fixturePairing ? ['--import', fixture] : []), resolve(cliPath), ...args],
    { env, encoding: 'utf8', timeout: 90000, maxBuffer: 4 * 1024 * 1024 });
  const output = (result.stdout ?? '') + (result.stderr ?? '');
  assert.equal(result.status, expected, `${args.join(' ')}: ${result.error?.message ?? output}`);
  assert.ok(!output.includes('test-secret-do-not-display'));
  assert.ok(!output.includes('runtime capabilities are unavailable'));
  return output;
}
try {
  createRequire(join(resolve(pluginPath), 'package.json'))('@matrix-org/matrix-sdk-crypto-nodejs');
  console.log('PASS: packaged native encryption library loads');
  run(['plugins', 'install', '--link', resolve(pluginPath), '--force', '--accept-capabilities']);
  run(['plugins', 'enable', 'grid']);
  console.log('PASS: isolated plugin installation and enablement');
  assert.match(run(['--help']), /grid/);
  const help = run(['grid', 'connect', '--help']);
  assert.match(help, /matrix\.mygrid\.app/);
  assert.match(help, /--homeserver/);
  assert.match(run(['plugins', 'inspect', 'grid', '--runtime', '--json']), /grid_get_location/);
  console.log('PASS: real CLI metadata and tool registration');
  const output = run(['grid', 'connect'], { fixturePairing: true, expected: 1 });
  assert.match(output, /123456/);
  assert.match(output, /Pairing expired/);
  const image = output.match(/QR image: (.+\.png)/)?.[1];
  assert.ok(image, 'The actual CLI must expose the QR image to the agent');
  assert.ok(image.startsWith(join(profile, 'media', 'grid') + '/'),
    'Use the active profile’s allowed media folder so chat can attach the QR');
  await assert.rejects(stat(image), { code: 'ENOENT' });
  console.log('PASS: packaged plugin installs in current OpenClaw; metadata, hosted pairing, QR, and cleanup work');
} finally {
  await rm(profile, { recursive: true, force: true });
}
