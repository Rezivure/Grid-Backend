import { chmod, mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import lockfile from 'proper-lockfile';

export async function privateDirectory(directory) {
  await mkdir(directory, { recursive: true, mode: 0o700 });
  await chmod(directory, 0o700);
}

export async function readState(directory, name) {
  try { return JSON.parse(await readFile(join(directory, name), 'utf8')); }
  catch (error) {
    if (error.code === 'ENOENT') return null;
    throw new Error('Could not read Grid private state. Check its permissions and integrity.');
  }
}

export async function writeState(directory, name, value, { expectedId } = {}) {
  await privateDirectory(directory);
  const release = await lockfile.lock(join(directory, name), { realpath: false, retries: 3 });
  try {
    if (expectedId !== undefined && (await readState(directory, name))?.id !== expectedId) return;
    const temporary = join(directory, `.${name}.${randomUUID()}`);
    await writeFile(temporary, JSON.stringify(value), { mode: 0o600, flag: 'wx' });
    await rename(temporary, join(directory, name));
  } finally { await release(); }
}

// Server responses choose storage paths and text an agent can read, so accept
// only the exact shapes Grid Backend issues.
const PAIRING_ID = /^[a-f0-9]{32}$/;
const USER_ID = /^@[^\s:]+:\S+$/;
const isText = value => typeof value === 'string' && value.length > 0;
const matches = (pattern, value) => typeof value === 'string' && pattern.test(value);

export function parsePairing(response) {
  const expires = Date.parse(response?.expires_at);
  if (!matches(PAIRING_ID, response?.id) || !isText(response.secret) ||
      !matches(/^[0-9]{6}$/, response.confirmation_code) || !Number.isFinite(expires)) {
    throw new Error('Grid returned invalid pairing details. Please retry.');
  }
  return { id: response.id, secret: response.secret, confirmation_code: response.confirmation_code,
    expires_at: new Date(expires).toISOString(), qr: `grid-agent://pair/${response.id}` };
}

// Returns null while the owner has not approved yet.
export function parseClaim(response, pairing) {
  if (response?.status === 'pending') return null;
  if (response?.status !== 'approved' || response.id !== pairing.id ||
      !matches(/^!\S+$/, response.room_id) || !matches(USER_ID, response.owner_user_id) ||
      !matches(USER_ID, response.user_id) || !isText(response.access_token) || !isText(response.device_id)) {
    throw new Error('Grid returned an invalid approval. Remove the connection in Grid and connect again.');
  }
  return { id: pairing.id, room_id: response.room_id, owner_user_id: response.owner_user_id,
    homeserver: secureUrl(response.homeserver), user_id: response.user_id,
    access_token: response.access_token, device_id: response.device_id };
}

export async function readSession(directory) {
  const session = await readState(directory, 'session.json');
  if (session === null) return null;
  if (!matches(PAIRING_ID, session.id) || !isText(session.secret)) {
    throw new Error('Could not read Grid private state. Check its permissions and integrity.');
  }
  return session;
}

export async function clearPairingCache(directory, id) {
  for (const name of ['location.json', 'decryption-failure.json']) {
    await writeState(directory, name, null, { expectedId: id });
  }
}

export function secureUrl(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash) {
    throw new Error('Grid requires an HTTPS server URL without credentials.');
  }
  return url.href.replace(/\/$/, '');
}

export async function discoverAgentApi(homeserver, fetcher = fetch) {
  const server = new URL(secureUrl(homeserver));
  if (server.pathname !== '/') throw new Error('Use the HTTPS client homeserver address without a path.');
  const base = server.origin + '/_grid/v1';
  const response = await fetcher(base + '/capabilities', {
    redirect: 'error', signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error('This homeserver does not have Grid Backend agent support.');
  const capabilities = await response.json();
  if (capabilities.version !== 1 || capabilities.modules?.agents?.version !== 1) {
    throw new Error('This homeserver uses an unsupported Grid agent API.');
  }
  if (!capabilities.modules.agents.enabled) throw new Error('Agent linking is disabled by this server’s operator.');
  return base;
}

export async function request(base, path, body) {
  const response = await fetch(secureUrl(base) + path, {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(15000),
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`Grid request failed (${response.status}). Retry or scan a new code.`);
  try { return await response.json(); }
  catch { throw new Error('Grid returned an unreadable response. Please retry.'); }
}

// Read only the paired owner's decrypted location. Never pass arbitrary Matrix
// message text into an agent prompt, and never let an old retry replace a new fix.
export function locationFromEvent(session, roomId, event, previous, now = Date.now()) {
  const c = event.content;
  if (roomId !== session.room_id || event.sender !== session.owner_user_id ||
      event.type !== 'm.room.message' || c?.msgtype !== 'm.location') return null;
  const match = /^geo:(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)(?:;u=\d+(?:\.\d+)?)?$/.exec(c.geo_uri);
  const captured = Date.parse(c.captured_at);
  const accuracy = c.accuracy;
  if (!match || !Number.isFinite(captured) || captured > now + 60000 ||
      captured < Date.parse(session.approved_at) ||
      typeof accuracy !== 'number' || !Number.isFinite(accuracy) || accuracy < 0 || accuracy > 100) return null;
  const latitude = Number(match[1]), longitude = Number(match[2]);
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180 ||
      (previous && captured <= Date.parse(previous.captured_at))) return null;
  return { latitude, longitude, accuracy_m: accuracy, captured_at: new Date(captured).toISOString(),
    received_at: new Date(now).toISOString() };
}

export function decryptionFailureFromEvent(session, roomId, event, now = Date.now()) {
  if (roomId !== session.room_id || event.sender !== session.owner_user_id ||
      event.type !== 'm.room.encrypted' || event.content?.['app.mygrid.agent'] !== session.id ||
      !Number.isFinite(event.origin_server_ts) || event.origin_server_ts < Date.parse(session.approved_at)) return null;
  return { id: session.id, received_at: new Date(now).toISOString() };
}

// Only these server states may appear in a tool result.
const SHARING_STATES = new Set(['pending', 'provisioning', 'approved', 'active', 'revoking', 'revoked']);

export async function getLocation(directory, call = request, now = Date.now()) {
  const session = await readSession(directory);
  if (!session) return { status: 'not_linked', message: 'Run the Grid connector pairing command and approve in Grid.' };
  let status;
  try { status = await call(session.auth_url, `/agents/${session.id}/status`, { secret: session.secret }); }
  catch { status = null; }
  if (!SHARING_STATES.has(status?.state) ||
      (status.state === 'active' && typeof status.sharing_enabled !== 'boolean')) {
    return { status: 'unavailable', message: 'Could not verify Grid sharing permission.' };
  }
  if (['revoking', 'revoked'].includes(status.state)) await clearPairingCache(directory, session.id);
  if (status.state !== 'active' || !status.sharing_enabled) {
    return { status: status.state === 'active' ? 'paused' : status.state };
  }
  const cached = await readState(directory, 'location.json');
  const failure = await readState(directory, 'decryption-failure.json');
  if (failure?.id === session.id && (!cached || cached.id !== session.id ||
      Date.parse(failure.received_at) > Date.parse(cached.location.received_at))) {
    return { status: 'decryption_failed',
      message: 'Grid received an encrypted update but could not decrypt it. Update Grid to 2.2.4 or later and this connector to the latest version, keep the receiver running, then use Send location now in Linked agents. If it persists, report decryption_failed and both versions to Grid support.' };
  }
  if (!cached || cached.id !== session.id) return { status: 'waiting_for_location' };
  const age = Math.max(0, Math.floor((now - Date.parse(cached.location.captured_at)) / 1000));
  return { status: 'last_known', ...cached.location, age_seconds: age, stale: age > 300 };
}
