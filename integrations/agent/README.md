# Grid agent connector

Share encrypted Grid locations with **MCP-compatible agents or OpenClaw**.
Both integrations use the same pairing, encrypted receiver, and permission checks.
For a local MCP client, start with the [MCP setup guide](MCP.md).

## OpenClaw setup

Connect a personal OpenClaw installation to a Grid account. Approval happens on
the phone. The plugin receives encrypted location updates in a dedicated Matrix
room and exposes one tool, `grid_get_location`. Receiving an update does not run
an LLM or post a chat message.

Install Grid Backend on your homeserver and enable its agents feature. Use a
compatible Grid app build that discovers `/_grid/v1/capabilities`. This supports
one Grid owner per OpenClaw installation and requires Node 24+.

## Install and connect

```sh
cd integrations/agent
npm ci
openclaw plugins install --link .
openclaw plugins enable grid
openclaw gateway restart
openclaw grid connect --homeserver https://matrix.example.org --name "My assistant"
```

If an earlier checkout was linked from `integrations/openclaw`, reinstall from
this directory and restart the gateway. The `grid` plugin ID, configuration, and
existing private state directory are unchanged; keep that state to retain pairing.

Connector 0.2.3 saves its Matrix sync position after encryption keys are stored.
This prevents a stop during pairing or restart from skipping a received key.
It does not restore keys already skipped by an older receiver. Keep the existing
private state directory when updating.

If OpenClaw uses a plugin allowlist, include `grid`. If your agent uses a tool
allowlist, include `grid_get_location`. The command displays a QR code in the
computer's terminal. On the phone:

1. Open **Settings → Linked agents → Connect an agent**.
2. Scan the computer's QR code.
3. Compare the six-digit code on both screens and approve location access.

The existing add-friend scanner also recognizes these pairing codes. Pairing
expires after five minutes. The QR contains only a random pairing identifier;
the secret that claims the bot session stays on the computer. The bot receives
its own Matrix account and encryption device, never the owner's login token.
The dedicated room preserves `Grid:Direct` naming and adds `app.mygrid.agent`
metadata. It disables federation. The server rejects older clients' unmarked
contact broadcasts and checks current permission before accepting each marked
location send, so per-agent pause also applies at the server.

Keep the OpenClaw gateway running to receive updates. Its existing profile state
directory contains a private `grid/` directory for credentials, encryption keys,
and the latest location. Preserve this directory across restarts. The receiver
uses a process lock to protect the crypto database. Do not share it between hosts
or separate OpenClaw installations.

For a different deployment, configure `plugins.entries.grid.config`:

```json
{
  "homeserver": "https://matrix.example.org",
  "stateDir": "/absolute/private/path/grid"
}
```

The homeserver URL must use HTTPS. `stateDir` is optional; its parent directories
must also be private. All agents allowed to use this plugin in the installation
can access the connected owner's location.

## What the agent sees

An available result has `status: "last_known"`, latitude, longitude,
`accuracy_m`, `captured_at`, `received_at`, `age_seconds`, and `stale`.
`stale` becomes true after five minutes. The tool always checks current server
permission before returning cached coordinates. If that check fails, or access
is paused or removed, it returns a status without coordinates.
`waiting_for_location` means no accepted update is available yet.
`decryption_failed` means an encrypted update arrived from the paired phone but
could not be decrypted. Keep the receiver running and send a new location from
Grid. The status includes no message body, encryption key, or coordinates.

The phone's sharing mode, global pause, home pause, accuracy threshold, operating
system, and connectivity determine freshness. The tool does not wake the phone
or request a new GPS fix. Grid sends coordinates, accuracy and timestamps;
battery, charging state, speed and heading are excluded from agent messages.
Grid also excludes its normal avatar and map-marker exchanges from these rooms.
The receiver ignores plaintext messages, other senders/rooms, malformed fixes,
pre-connection captures and older retried fixes. Arbitrary message text never
becomes tool output.

## Manage access

Agents appear with an **Agent** badge in Contacts; tapping one opens Linked
agents. That screen offers pause/resume, removal, and the last location this
phone successfully sent. Newer app builds show recent sends in an expandable list. A successful
send is not proof that the agent read the update.

Removal blocks new sends on that phone immediately and revokes all Matrix
sessions for the bot account. An offline removal stays pending and retries;
until the server receives it, the agent may still read updates already delivered.
Removing or pausing cannot erase copies an agent or AI provider already retained.
To reconnect, remove the old connection in Grid and run the connect command again.

## Developer validation

```sh
npm test
```

Unit tests cover filtering, freshness, permission denial, persistent private
storage, room validation, and plugin registration. The live check uses real PostgreSQL, upstream Synapse, the standalone Grid API,
normal Matrix accounts, and the actual OpenClaw receiver. It exercises pairing,
encrypted delivery, old-client rejection, pause, crypto restart, and revocation.
See the repository's `docs/testing.md` for the isolated test setup.

Physical iOS/Android camera and background-location behavior must also be tested
before shipping a compatible app release. Group agents, cross-server agent rooms,
and multiple Grid owners in one OpenClaw installation are not supported.
