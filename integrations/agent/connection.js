import { fork } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import QRCode from 'qrcode';
import { cryptoLibraryReady, ensureCryptoLibrary } from './crypto-library.js';
import { clearPairingCache, parseClaim, parsePairing, privateDirectory, readSession, request, secureUrl, writeState } from './state.js';

const workerPath = fileURLToPath(new URL('./worker.js', import.meta.url));
function launch(directory) {
  const worker = fork(workerPath, [directory], { stdio: 'ignore' });
  worker.on('error', () => {}); // Never forward crypto/session errors into agent logs.
  return worker;
}
async function stopWorker(worker) {
  if (!worker || worker.exitCode !== null || worker.signalCode !== null) return;
  const exited = once(worker, 'exit');
  worker.kill();
  const timeout = setTimeout(() => worker.kill('SIGKILL'), 5000);
  timeout.unref();
  try { await exited; } finally { clearTimeout(timeout); }
}

export function startReceiver(directory) {
  let worker;
  let installing;
  let retryAt = 0;
  const stopping = new AbortController();
  // Each OpenClaw start runs a fresh plugin copy. Restore the library only for an
  // already paired agent, and wait between failed attempts.
  const install = async () => {
    try {
      if (await readSession(directory)) await ensureCryptoLibrary(directory, { signal: stopping.signal });
    } catch { retryAt = Date.now() + 60000; }
  };
  const ensure = () => {
    if (stopping.signal.aborted || installing) return;
    if (worker && worker.exitCode === null && worker.signalCode === null) return;
    let ready;
    try { ready = cryptoLibraryReady(); } catch { return; }
    if (ready) { worker = launch(directory); return; }
    if (Date.now() >= retryAt) installing = install().finally(() => { installing = undefined; });
  };
  ensure();
  const timer = setInterval(ensure, 5000);
  return async () => {
    clearInterval(timer);
    stopping.abort();
    await installing;
    await stopWorker(worker);
  };
}

export async function connect(directory, authUrl, name, output = console.log, imageDirectory = directory) {
  await privateDirectory(directory);
  const existing = await readSession(directory);
  if (existing) {
    const status = await request(existing.auth_url, `/agents/${existing.id}/status`, { secret: existing.secret });
    if (status.state !== 'revoked') {
      throw new Error('Remove the existing connection in Grid → Settings → Linked agents before reconnecting.');
    }
    await clearPairingCache(directory, existing.id);
    await writeState(directory, 'session.json', null, { expectedId: existing.id });
  }
  await ensureCryptoLibrary(directory, { output });
  const pairing = parsePairing(await request(authUrl, '/agent-pairings', { name }));
  const qrImage = join(imageDirectory, `pairing-${randomUUID()}.png`);
  let worker;
  try {
    await privateDirectory(imageDirectory);
    await writeFile(qrImage, await QRCode.toBuffer(pairing.qr, { width: 512, margin: 4 }), { mode: 0o600, flag: 'wx' });
    output(await QRCode.toString(pairing.qr, { type: 'terminal', small: true }));
    output(`In Grid, open Settings → Linked agents → Connect agent.\nScan this code and check that both screens show ${pairing.confirmation_code}.\nQR image: ${qrImage}\nExpires: ${pairing.expires_at}\nPairing: ${pairing.qr}`);
    while (Date.now() < Date.parse(pairing.expires_at)) {
      const claimed = parseClaim(await request(authUrl, `/agent-pairings/${pairing.id}/claim`, { secret: pairing.secret }), pairing);
      if (claimed) {
        await writeState(directory, 'session.json', { ...claimed, secret: pairing.secret,
          auth_url: secureUrl(authUrl), approved_at: new Date().toISOString() });
        worker = launch(directory);
        while (Date.now() < Date.parse(pairing.expires_at)) {
          const status = await request(authUrl, `/agents/${pairing.id}/status`, { secret: pairing.secret });
          if (status.state === 'active') {
            output('Grid linked. Location delivery is not verified yet. Keep the receiver running and call grid_get_location; only last_known confirms a readable location.');
            return;
          }
          if (['revoked', 'revoking'].includes(status.state)) throw new Error('Pairing was removed in Grid.');
          await delay(3000);
        }
        break;
      }
      await delay(3000);
    }
    throw new Error(worker
      ? 'Pairing expired after approval. Remove the incomplete connection in Grid and connect again.'
      : 'Pairing expired before approval. Run connect again to show a fresh QR code.');
  } finally {
    try { await stopWorker(worker); }
    finally { await rm(qrImage, { force: true }); }
  }
}
