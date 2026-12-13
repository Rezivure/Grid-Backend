# Grid for MCP agents

Run Grid alongside an agent that supports local MCP servers over stdio. It
exposes one read-only tool, `grid_get_location`. Pairing happens in your terminal;
approval happens in Grid on your phone. Both hosted Grid and self-hosted Grid
Backend homeservers are supported when their agents feature is enabled.

This is a local connector, not a hosted HTTP endpoint. Clients that only accept
remote server URLs cannot use it directly. Install it on the computer or server
where your MCP client launches its tools.

## Install and pair

You need Node 24+, npm, a compatible Grid app, and a homeserver with agents
enabled. Installation downloads the Matrix SDK's native encryption library.
Source installation does not require an npm registry publication.

```sh
git clone https://github.com/Rezivure/Grid-Backend.git
cd Grid-Backend/integrations/agent
npm ci
node cli.js connect --homeserver https://matrix.example.org \
  --name "My MCP assistant" --state-dir "$HOME/.grid/my-assistant"
```

Use the HTTPS homeserver shown in your Grid account. In Grid, open **Settings →
Linked agents → Connect an agent**, scan the terminal's QR code, compare the
six-digit code on both screens, and approve. The QR has an opaque pairing ID;
the secret that claims the agent session stays on this machine. The connector
gets its own Matrix account/device, never your phone's login token.

Use a separate private directory and pairing for each agent setup you want to
pause or remove independently. The default without `--state-dir` is `~/.grid/mcp`.
Every client or agent given the same directory shares that one permission.
Preserve the directory across restarts: it contains credentials, encryption keys,
and the latest location. Keep its parent directories private. Do not put it in a
repository or share it across hosts.

## Update an existing connection

Stop the MCP server, update this checkout with `git pull --ff-only`, and run
`npm ci` in `integrations/agent`. Restart using the same `--state-dir`; you do
not need to pair again. Version 0.2.1 also repairs permissions on existing crypto
storage when the receiver starts (directories 0700, files 0600 on Unix).

Connector 0.2.3 saves its Matrix sync position after encryption keys are stored.
This prevents a stop during pairing or restart from skipping a received key.
It does not restore keys already skipped by an older receiver. Keep the existing
private state directory when updating.

If Grid shows no confirmed location yet, open Linked agents and use **Send
location now** (Grid 2.2.1+). The phone must have location permission and sharing
must be enabled. A sent timestamp confirms Matrix accepted the encrypted update;
it does not confirm the agent decrypted or read it. Connector 0.2.2 reports
`decryption_failed` when an encrypted update arrives but cannot be decrypted,
instead of reporting `waiting_for_location`.

## Configure your agent

Configure the MCP client to launch this command, using the same state directory:

```sh
node /absolute/path/to/Grid-Backend/integrations/agent/cli.js serve \
  --state-dir /absolute/path/to/private/my-assistant
```

Use absolute paths in client configuration; JSON does not expand `$HOME` or `~`.
If a desktop app cannot find Node 24, set `command` to that Node executable's
absolute path. For clients using `mcpServers`, such as Claude Desktop:

```json
{
  "mcpServers": {
    "grid": {
      "command": "node",
      "args": [
        "/absolute/path/to/Grid-Backend/integrations/agent/cli.js",
        "serve",
        "--state-dir",
        "/absolute/path/to/private/my-assistant"
      ]
    }
  }
}
```

For Claude Code:

```sh
claude mcp add --transport stdio --scope user grid -- \
  node /absolute/path/to/Grid-Backend/integrations/agent/cli.js serve \
  --state-dir /absolute/path/to/private/my-assistant
```

In VS Code, use **MCP: Add Server → Command (stdio)** and enter the launch command.
Choose personal configuration so your location tool is not distributed with a
project. Other clients should use their equivalent local/stdio setup. See the
official [Claude Code](https://code.claude.com/docs/en/mcp) and
[VS Code](https://code.visualstudio.com/docs/copilot/customization/mcp-servers)
instructions for current client settings and tool permissions.

Start the server, allow its tool, and ask: **“Use Grid to tell me my last shared
location and how old it is.”** Confirm it calls `grid_get_location`. Pairing is a
terminal command, not an agent tool; the model cannot approve itself or choose a
different owner through tool arguments.

## Updates and privacy

The MCP process starts the encrypted receiver and stops it when the client closes
the connection. Keep your agent host and MCP server running for continuous
updates. After a restart, the receiver resumes with its saved encryption state.
A sleeping or offline host cannot receive updates until it reconnects. Receiving
an update does not invoke a model or automatically start an agent task.

The tool returns latitude, longitude, accuracy, capture/receipt times, age in
seconds, and a stale flag (older than five minutes). It reads the last shared fix;
it cannot wake the phone or request live GPS. Phone permissions, sharing mode,
global/home pause, and connectivity still apply.

Every call checks current server permission. Paused, removed, or unverifiable
access returns no coordinates, even if a location is cached. Grid's Linked agents
screen shows the last location this phone sent and lets you pause or remove each
connection. A successful send is not proof that the agent read it.

Decryption happens on the agent's machine. When the tool returns a location,
the agent host and its AI provider may receive or retain it. Removal cannot erase
copies already retained. Offline removal reaches the server when the phone
reconnects.

## Validation and limits

Automated tests cover real stdio clients with legacy and modern MCP negotiation,
tool discovery, argument rejection, private-state errors, and receiver shutdown.
The live suite tests the CLI and MCP tool against Synapse with encrypted delivery,
pause, restart, operator-disable, and revocation. Client examples are configuration
guidance; each desktop application has not been manually tested. Physical-phone
testing is still required.

One Grid owner is supported per state directory. Group agents, cross-homeserver
rooms, remote HTTP/OAuth connectors, and automatic location-triggered agent
actions are not included.
