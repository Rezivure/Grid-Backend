import { createHash, randomUUID } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { readFile, rename, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { privateDirectory } from './state.js';

// OpenClaw installs directory plugins with npm scripts disabled, so the Matrix
// SDK's own postinstall never fetches its native library. Fetch the same release
// file when the owner connects Grid, and accept only these published digests.
// OpenClaw also runs plugins from a temporary copy, so keep the verified file in
// Grid's private state and place it beside the SDK in each copy that needs it.
const VERSION = '0.7.0';
const RELEASE = `https://github.com/matrix-org/matrix-rust-sdk-crypto-nodejs/releases/download/v${VERSION}`;
const DIGESTS = {
  'darwin-arm64': '84a805e11ab5cf65fdac62ae0841b6f898e5637dd25ec922d0be349ba570cee4',
  'darwin-x64': '30053cc1f3fd22a4b4d3c63fc8dd1949bd2d61c5ff94dde0786fa2b55848902e',
  'linux-arm-gnueabihf': 'db88d413bfe578bba0b387e897b930123f86c281c072b4a8c669034ed10b34e5',
  'linux-arm64-gnu': '31c181376af0298bbd91e64ede09685f6830971f41c6158404006c6907d2ddc1',
  'linux-arm64-musl': 'c5d3e864965960b0f4f90c148df3a8faf6192b1b2e7fe46ccea625d9cbad7024',
  'linux-riscv64-gnu': 'f06ffdaa2f804164282a957a3fb52a3c25047c1537d6900721a781ac6ca94c98',
  'linux-s390x-gnu': '2a2788942d10e93a6ec277b4027f208e2f985432cd3a2f1516638b56cccdd98f',
  'linux-x64-gnu': '5a880046c21d6e6997acda6b999e1bc07b0400ceb90be06554fefff6dfe45249',
  'linux-x64-musl': '12bb9afe19ae9d5e48f2a3cd0936959c76f44f59e4d422412392ea92cb7d92f6',
  'win32-arm64-msvc': 'c67f9cf7406190bc99c21d362d0622379a45d264362e74c32c1e052f0df6b744',
  'win32-x64-msvc': 'be21569750867d581982efe38b6bc8a31f01ba2667e89c70775d75fa02d36490',
};

const isMusl = () => !process.report.getReport().header.glibcVersionRuntime;

export function libraryTarget(platform = process.platform, arch = process.arch, musl = isMusl) {
  let target = `${platform}-${arch}`;
  if (platform === 'win32') target += '-msvc';
  if (platform === 'linux') {
    if (arch === 'arm') target += '-gnueabihf';
    else target += ['x64', 'arm64'].includes(arch) && musl() ? '-musl' : '-gnu';
  }
  if (!DIGESTS[target]) throw new Error(`Grid encryption is not available for ${platform} ${arch}.`);
  return target;
}

// Resolve the copy that the Matrix SDK itself will load.
function sdkDirectory() {
  const sdk = createRequire(import.meta.url).resolve('@vector-im/matrix-bot-sdk');
  return dirname(createRequire(sdk).resolve('@matrix-org/matrix-sdk-crypto-nodejs'));
}

const libraryPath = (directory, target) => join(directory, `matrix-sdk-crypto.${target}.node`);

export function cryptoLibraryReady({ directory = sdkDirectory(), target = libraryTarget() } = {}) {
  return existsSync(libraryPath(directory, target));
}

const verified = (library, target) =>
  createHash('sha256').update(library).digest('hex') === DIGESTS[target];

async function replaceFile(path, content) {
  const temporary = `${path}.${randomUUID()}.tmp`;
  try {
    await writeFile(temporary, content, { mode: 0o600, flag: 'wx' });
    await rename(temporary, path);
  } finally {
    await rm(temporary, { force: true });
  }
}

async function download(target, fetcher, signal) {
  const timeout = AbortSignal.timeout(300000);
  const response = await fetcher(`${RELEASE}/matrix-sdk-crypto.${target}.node`,
    { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
  if (!response.ok) throw new Error(`the download returned HTTP ${response.status}`);
  const library = Buffer.from(await response.arrayBuffer());
  if (!verified(library, target)) throw new Error('the downloaded file did not match its expected checksum');
  return library;
}

export async function ensureCryptoLibrary(stateDirectory, { directory = sdkDirectory(),
  target = libraryTarget(), fetcher = fetch, signal, output = () => {} } = {}) {
  if (cryptoLibraryReady({ directory, target })) return;
  const { version } = JSON.parse(readFileSync(join(directory, 'package.json'), 'utf8'));
  if (version !== VERSION) throw new Error(`Grid needs Matrix encryption library ${VERSION}, but ${version} is installed.`);
  try {
    const cache = join(stateDirectory, 'native');
    const saved = join(cache, `${VERSION}-${target}.node`);
    let library = await readFile(saved).catch(() => null);
    if (!library || !verified(library, target)) {
      output('Downloading the Matrix encryption library…');
      library = await download(target, fetcher, signal);
      await privateDirectory(stateDirectory);
      await privateDirectory(cache);
      await replaceFile(saved, library);
    }
    await replaceFile(libraryPath(directory, target), library);
  } catch (error) {
    throw new Error(`Could not install the Matrix encryption library: ${error.message}.`, { cause: error });
  }
}
