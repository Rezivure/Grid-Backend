import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import { discoverAgentApi, getLocation } from './state.js';
import { connect, startReceiver } from './connection.js';
export { connect } from './connection.js';

export default {
  id: 'grid', name: 'Grid',
  register(api) {
    if (['setup-only', 'memory-backend'].includes(api.registrationMode)) return;
    const config = api.pluginConfig ?? {};
    // CLI discovery cannot access runtime capabilities; resolve only on use.
    const hostState = () => api.runtime?.state?.resolveStateDir?.() ?? process.env.OPENCLAW_STATE_DIR ?? join(homedir(), '.openclaw');
    const directory = () => resolve(config.stateDir ?? join(hostState(), 'grid'));
    api.registerCli(({ program }) => {
      program.command('grid').description('Connect your Grid location')
        .command('connect').option('--name <name>', 'Name shown in Grid', 'OpenClaw')
        .option('--homeserver <url>', 'Your HTTPS Matrix client homeserver address', config.homeserver ?? 'https://matrix.mygrid.app')
        .action(async ({ name, homeserver }) => {
          await connect(directory(), await discoverAgentApi(homeserver), name,
            console.log, join(hostState(), 'media', 'grid'));
        });
    }, { commands: ['grid'] });
    if (api.registrationMode === 'cli-metadata') return;
    api.registerTool({
      name: 'grid_get_location', label: 'Grid location',
      description: 'Read the Grid account owner’s last shared location after their approval. Always report captured_at and age_seconds; stale means older than five minutes. Never describe a stale fix as current. Does not request a fresh GPS fix.',
      parameters: { type: 'object', properties: {}, additionalProperties: false },
      async execute() {
        let result;
        try { result = await getLocation(directory()); }
        catch { result = { status: 'unavailable', message: 'Could not read Grid private state.' }; }
        return { content: [{ type: 'text', text: JSON.stringify(result) }] };
      },
    });
    if (api.registrationMode && api.registrationMode !== 'full') return;
    let stop;
    api.registerService({
      id: 'grid-location',
      start() { stop = startReceiver(directory()); },
      async stop() { await stop?.(); },
    });
  },
};
