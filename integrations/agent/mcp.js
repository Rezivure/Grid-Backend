import { McpServer } from '@modelcontextprotocol/server';
import { serveStdio } from '@modelcontextprotocol/server/stdio';
import { z } from 'zod';
import { startReceiver } from './connection.js';
import { getLocation } from './state.js';

function createServer(directory) {
  const server = new McpServer({ name: 'grid', version: '0.2.1' });
  server.registerTool('grid_get_location', {
    description: 'Read the Grid owner’s last shared location after approval in Grid. Always report captured_at and age_seconds. stale means older than five minutes; never describe a stale fix as current. Does not request a new GPS fix.',
    inputSchema: z.object({}).strict(),
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  }, async () => {
    let result;
    try { result = await getLocation(directory); }
    catch { result = { status: 'unavailable', message: 'Could not read Grid private state.' }; }
    return { content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result };
  });
  return server;
}

export function serve(directory) {
  const stop = startReceiver(directory);
  const handle = serveStdio(() => {
    const server = createServer(directory);
    server.server.onclose = () => { void stop(); };
    return server;
  });
  const close = async () => { await handle.close(); await stop(); };
  process.once('SIGINT', close);
  process.once('SIGTERM', close);
  // EOF can precede the first protocol request, before the factory is called.
  process.stdin.once('end', () => { void stop(); });
  return handle;
}
