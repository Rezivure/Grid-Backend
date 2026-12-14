# Grid for MCP agents

Run Grid alongside an agent that supports local MCP servers over stdio. It
exposes one read-only tool, `grid_get_location`. Pairing happens in your terminal;
approval happens in Grid on your phone. Both hosted Grid and self-hosted Grid
Backend homeservers are supported when their agents feature is enabled.

This is a local connector, not a hosted HTTP endpoint. Clients that only accept
remote server URLs cannot use it directly. Install it on the computer or server
where your MCP client launches its tools.

## Install

You need Node 24+, npm, Grid 2.2.4 or later, and a homeserver with agents
enabled. Installation downloads the Matrix SDK's native encryption library.
Source installation does not require an npm registry publication.

```sh
git clone https://github.com/Rezivure/Grid-Backend.git
cd Grid-Backend/integrations/agent
node --version # Must be v24 or later.
npm ci
```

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

## Configure your agent before pairing

Configure the MCP client to launch this command, using the same state directory:

```sh
/absolute/path/to/node /absolute/path/to/Grid-Backend/integrations/agent/cli.js serve \
  --state-dir /absolute/path/to/private/my-assistant
```

Use absolute paths in client configuration; JSON does not expand `$HOME` or `~`.
Use the absolute path to the Node 24+ executable too. Check `node --version`
and `command -v node`. On Apple Silicon with Homebrew `node@24`, it is commonly
`/opt/homebrew/opt/node@24/bin/node`; that version is not added to PATH by default. For clients using `mcpServers`, such as Claude Desktop:

```json
{
  "mcpServers": {
    "grid": {
      "command": "/absolute/path/to/node",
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
  /absolute/path/to/node /absolute/path/to/Grid-Backend/integrations/agent/cli.js serve \
  --state-dir /absolute/path/to/private/my-assistant
```

In VS Code, use **MCP: Add Server → Command (stdio)** and enter the launch command.
Choose personal configuration so your location tool is not distributed with a
project. Other clients should use their equivalent local/stdio setup. See the
official [Claude Code](https://code.claude.com/docs/en/mcp) and
[VS Code](https://code.visualstudio.com/docs/copilot/customization/mcp-servers)
instructions for current client settings and tool permissions.

## Pair and start receiving

Run this in a terminal, using the same Node executable and state directory:

```sh
/absolute/path/to/node /absolute/path/to/Grid-Backend/integrations/agent/cli.js connect \
  --homeserver https://matrix.example.org --name "My MCP assistant" \
  --state-dir /absolute/path/to/private/my-assistant
```

Use the HTTPS homeserver shown in your Grid account. In Grid, open **Settings →
Linked agents → Connect an agent**, scan the terminal's QR code, compare the
six-digit code on both screens, and approve. The QR has an opaque pairing ID;
the secret that claims the agent session stays on this machine. The connector
gets its own Matrix account/device, never your phone's login token.

After connecting, start or restart your MCP client. An existing Claude Code
session needs a restart or reconnection through `/mcp` to discover a newly added
server. `connect` uses a temporary receiver and exits when linking is complete;
`serve` owns the ongoing receiver. Matrix queues keys and updates across this gap.
The receiver does not need to be online at the instant the phone sends its first
location. Keep `serve` running for continuous updates.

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
guidance; each desktop application has not been manually tested.

A physical iPhone/Claude Code field test on macOS on 13 December 2026 confirmed
location reads, a background update, pause/resume and removal after key delivery.
It also found first-key failures in earlier builds. Grid 2.2.4 repairs missing
encryption channels; the automated Dart-to-MCP test now sends the first key and
location with the receiver offline. Long-duration background reliability and
Android field coverage remain separate validation work.

One Grid owner is supported per state directory. Group agents, cross-homeserver
rooms, remote HTTP/OAuth connectors, and automatic location-triggered agent
actions are not included.

## Troubleshooting

| Tool status | Meaning and next step |
| --- | --- |
| `last_known` | An accepted fix is available. Check `captured_at`, `age_seconds` and `stale`; this is not a live GPS request. |
| `waiting_for_location` | No accepted fix yet. Keep the receiver running, check sharing, pause and location permission, then tap **Send location now**. |
| `decryption_failed` | An encrypted update arrived without a usable key. Update Grid to 2.2.4+ and the connector, restart the receiver with its existing state, then tap **Send location now**. If it persists, report both versions and this status; repeated re-pairing is not a reliable fix. |
| `paused` | Sharing is paused by the owner or server operator. Resume in Grid if appropriate. |
| `approved` | Setup has been approved but the room/receiver is not ready yet. Keep setup and the receiver running. |
| `revoking` | Removal is underway. No coordinates are returned. |
| `revoked` | Access was removed. The tool clears its cached location and decryption error; the receiver clears the session. |
| `not_linked` | No saved session. Pair in a terminal and approve on the phone. This also follows cleanup after removal. |
| `unavailable` | Permission or private state could not be verified. Check connectivity, file access and receiver setup; no coordinates are returned. |

If the tool is missing, restart the MCP client or reconnect it after adding the
server. If `connect` refuses an existing link, remove that agent in Grid first.
A location send can wait for a fresh GPS fix; the phone's send timestamp confirms
server acceptance, not successful agent decryption.

### Native encryption library installation

Some npm versions warn about an unapproved install script for
`@matrix-org/matrix-sdk-crypto-nodejs`. Its postinstall downloads the platform's
native encryption library from the matrix-org GitHub release. A warning alone
does not mean the library is missing. Verify it from `integrations/agent`:

```sh
node -e "require('@matrix-org/matrix-sdk-crypto-nodejs'); console.log('Native crypto loaded')"
```

Connector 0.2.5 includes a project-level approval for that exact native-library
version, so a normal `npm ci` runs it without a separate approval. Explicit
operator restrictions such as `--ignore-scripts` still apply.

If npm blocked that script and the library is missing, approve only that package
with `npm install-scripts approve @matrix-org/matrix-sdk-crypto-nodejs` on npm
versions supporting [install-scripts](https://docs.npmjs.com/cli/commands/npm-install-scripts/).
On older npm, use `npm rebuild @matrix-org/matrix-sdk-crypto-nodejs --ignore-scripts=false`.
Then repeat the load check. Do not disable script restrictions for every package.

## Removal, re-pairing and disk storage

The private state directory stores the session credentials, latest decrypted
location, decryption-error timestamp, and each pairing's encrypted-message keys
and sync position. It does not keep a location history. Connector 0.2.4 clears
both cached location and decryption error as soon as a tool call detects removal,
or on the receiver's next permission check (normally every 15 seconds). Network
failure can delay cleanup, but the tool still returns no coordinates.

The receiver clears the revoked session and exits to close its native database.
On its next start it deletes retired pairing folders, retaining the current
pairing. If the receiver is stopped, cleanup resumes at its next start. Do not
delete the active pairing's crypto folder: it contains the keys needed to decrypt.

To re-pair, remove the existing agent in Grid, then run `connect` with the same
state directory. To uninstall:

1. Remove the agent in **Grid → Settings → Linked agents**.
2. Stop its MCP client/receiver and remove the client configuration. For Claude
   Code: `claude mcp remove grid -s user`.
3. Delete that connector's private state directory once all receivers are stopped.

For old installations, after stopping all receivers you can delete retired
32-character pairing folders other than the ID in `session.json`. Never publish
that file or the state directory. Removal cannot erase copies already retained
by an agent or its AI provider.
