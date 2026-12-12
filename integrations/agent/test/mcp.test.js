import assert from 'node:assert/strict';
import test from 'node:test';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';

const cli = fileURLToPath(new URL('../cli.js', import.meta.url));

for (const mode of ['legacy', 'auto']) {
  test(`MCP ${mode} client discovers the read-only tool and cannot select another owner`, { timeout: 15000 }, async () => {
    const directory = await mkdtemp(join(tmpdir(), 'grid-mcp-test-'));
    const client = new Client({ name: 'grid-test', version: '1.0.0' }, { versionNegotiation: { mode } });
    const transport = new StdioClientTransport({ command: process.execPath,
      args: [cli, 'serve', '--state-dir', directory], stderr: 'pipe' });
    let errors = '';
    transport.stderr.on('data', data => { errors += data; });
    try {
      await client.connect(transport);
      if (mode === 'auto') assert.ok(client.getDiscoverResult(), 'must negotiate the modern protocol');
      const { tools } = await client.listTools();
      assert.deepEqual(tools.map(tool => tool.name), ['grid_get_location']);
      assert.equal(tools[0].annotations.readOnlyHint, true);
      assert.equal(tools[0].inputSchema.additionalProperties, false);
      const result = await client.callTool({ name: 'grid_get_location', arguments: {} });
      assert.equal(result.structuredContent.status, 'not_linked');
      assert.deepEqual(JSON.parse(result.content[0].text), result.structuredContent);
      const rejected = await client.callTool({ name: 'grid_get_location', arguments: { owner: '@someone:example.org' } });
      assert.equal(rejected.isError, true);
      await writeFile(join(directory, 'session.json'), 'broken private token DO-NOT-EXPOSE', { mode: 0o600 });
      const unreadable = await client.callTool({ name: 'grid_get_location', arguments: {} });
      assert.equal(unreadable.structuredContent.status, 'unavailable');
      assert.ok(!JSON.stringify(unreadable).includes('DO-NOT-EXPOSE'));
      assert.equal(errors, '');
    } finally {
      await client.close();
      await rm(directory, { recursive: true, force: true });
    }
  });
}

for (const shutdown of ['eof', 'SIGTERM', 'SIGKILL']) {
test(`MCP ${shutdown} stops its receiver and releases its lock before initialization`, { timeout: 10000 }, async () => {
  const directory = await mkdtemp(join(tmpdir(), 'grid-mcp-eof-'));
  const child = spawn(process.execPath, [cli, 'serve', '--state-dir', directory], { stdio: 'pipe' });
  const exited = once(child, 'exit');
  let output = '';
  child.stdout.on('data', data => { output += data; });
  try {
    let locked = false;
    for (let attempt = 0; attempt < 100; attempt++) {
      locked = await stat(directory + '.lock').then(() => true, () => false);
      if (locked) break;
      await delay(50);
    }
    assert.ok(locked, 'receiver must actually start');
    if (shutdown === 'eof') child.stdin.end();
    else child.kill(shutdown);
    const [code, signal] = await exited;
    assert.equal(code, shutdown === 'SIGKILL' ? null : 0);
    assert.equal(signal, shutdown === 'SIGKILL' ? 'SIGKILL' : null);
    for (let attempt = 0; attempt < 100; attempt++) {
      if (!await stat(directory + '.lock').then(() => true, () => false)) break;
      await delay(50);
    }
    await assert.rejects(stat(directory + '.lock'), { code: 'ENOENT' });
    assert.equal(output, '', 'stdout must contain protocol messages only');
  } finally {
    child.kill('SIGKILL');
    await rm(directory, { recursive: true, force: true });
  }
});
}
