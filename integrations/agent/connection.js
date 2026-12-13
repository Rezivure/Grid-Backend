import { fork } from 'node:child_process';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import QRCode from 'qrcode';
import { clearPairingCache, privateDirectory, readState, request, secureUrl, writeState } from './state.js';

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
  const ensure = () => {
    if (worker && worker.exitCode === null && worker.signalCode === null) return;
    worker = launch(directory);
  };
  ensure();
  const timer = setInterval(ensure, 5000);
  return async () => { clearInterval(timer); await stopWorker(worker); };
}

export async function connect(directory, authUrl, name, output = console.log) {
  await privateDirectory(directory);
  const existing = await readState(directory, 'session.json');
  if (existing) {
    const status = await request(existing.auth_url, `/agents/${existing.id}/status`, { secret: existing.secret });
    if (status.state !== 'revoked') {
      throw new Error('Remove the existing connection in Grid → Settings → Linked agents before reconnecting.');
    }
    await clearPairingCache(directory, existing.id);
    await writeState(directory, 'session.json', null, { expectedId: existing.id });
  }
  const pairing = await request(authUrl, '/agent-pairings', { name });
  output(await QRCode.toString(pairing.qr, { type: 'terminal', small: true }));
  output(`In Grid, open Settings → Linked agents → Connect agent.\nScan this code and check that both screens show ${pairing.confirmation_code}.\nPairing: ${pairing.qr}`);
  let worker;
  try {
    while (Date.now() < Date.parse(pairing.expires_at)) {
      const claimed = await request(authUrl, `/agent-pairings/${pairing.id}/claim`, { secret: pairing.secret });
      if (claimed.status === 'approved') {
        await writeState(directory, 'session.json', { ...claimed, secret: pairing.secret,
          auth_url: secureUrl(authUrl), approved_at: new Date().toISOString() });
        worker = launch(directory);
        while (Date.now() < Date.parse(pairing.expires_at)) {
          const status = await request(authUrl, `/agents/${pairing.id}/status`, { secret: pairing.secret });
          if (status.state === 'active') {
            output('Grid connected. Keep your Grid receiver running to receive location updates.');
            return;
          }
          if (['revoked', 'revoking'].includes(status.state)) throw new Error('Pairing was removed in Grid.');
          await delay(3000);
        }
        break;
      }
      await delay(3000);
    }
    throw new Error('Pairing expired. Remove the incomplete connection in Grid and connect again.');
  } finally { await stopWorker(worker); }
}
