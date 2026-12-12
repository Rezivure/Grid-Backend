#!/usr/bin/env node
import { parseArgs } from 'node:util';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import { connect } from './connection.js';
import { discoverAgentApi } from './state.js';

try {
  const { values, positionals } = parseArgs({ allowPositionals: true, options: {
    'state-dir': { type: 'string' }, homeserver: { type: 'string' }, name: { type: 'string' },
    help: { type: 'boolean', short: 'h' },
  } });
  if (values.help) {
    console.log('grid-agent connect --homeserver https://matrix.example.org [--name "My agent"] [--state-dir /private/path]\ngrid-agent serve [--state-dir /private/path]');
  } else {
    if (positionals.length !== 1 || !['connect', 'serve'].includes(positionals[0])) {
      throw new Error('Use grid-agent connect or grid-agent serve. See --help.');
    }
    const directory = resolve(values['state-dir'] ?? join(homedir(), '.grid', 'mcp'));
    if (positionals[0] === 'connect') {
      if (!values.homeserver) throw new Error('Set --homeserver to the HTTPS server shown in your Grid account.');
      await connect(directory, await discoverAgentApi(values.homeserver), values.name ?? 'MCP agent');
    } else {
      if (values.homeserver || values.name) throw new Error('Set --homeserver and --name during connect, not serve.');
      const { serve } = await import('./mcp.js');
      serve(directory);
    }
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
