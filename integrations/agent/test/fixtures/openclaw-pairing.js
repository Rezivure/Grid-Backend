// The real CLI exercises discovery and QR creation without contacting production.
const download = globalThis.fetch;
const library = 'https://github.com/matrix-org/matrix-rust-sdk-crypto-nodejs/releases/download/';
globalThis.fetch = async (url, options = {}) => {
  if (String(url).startsWith(library)) return download(url, options); // Real public release file.
  if (url === 'https://matrix.mygrid.app/_grid/v1/capabilities') {
    return new Response(JSON.stringify({ version: 1, modules: { agents: { version: 1, enabled: true } } }));
  }
  if (url === 'https://matrix.mygrid.app/_grid/v1/agent-pairings' && options.method === 'POST') {
    return new Response(JSON.stringify({ id: '0123456789abcdef0123456789abcdef', qr: 'grid-agent://pair/0123456789abcdef0123456789abcdef',
      confirmation_code: '123456', secret: 'test-secret-do-not-display',
      expires_at: new Date(Date.now() - 1000).toISOString() }));
  }
  throw new Error('Unexpected network call in isolated OpenClaw setup test');
};
