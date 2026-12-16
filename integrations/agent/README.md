# Grid: Private Location Sharing

Let your agent know where you are, without giving up your privacy. Grid is a free
app for iPhone and Android that shares your location with end-to-end encryption.
This plugin lets you share it with your own agent too.

[Website](https://mygrid.app/agents) · [App Store](https://apps.apple.com/app/id6736839927) · [Google Play](https://play.google.com/store/apps/details?id=app.mygrid.grid) · [Discord](https://discord.gg/cJrQXMn6Hk)

![Grid on iPhone and Android](https://raw.githubusercontent.com/Rezivure/Grid-Mobile/main/.github/readme/grid-screens-dark.png)

## What you can ask

- "Where was I last, and how old is that location?"
- "How far am I from the nearest train station?"
- "What's the weather where I am?"

Your agent sees the last location your phone shared, how accurate it is and how
old it is. You approve the agent on your phone, and can pause or remove it anytime.
Your location is decrypted on the computer running your agent. If the agent uses a
cloud model, that AI provider can see a location when the agent looks it up.

## Get started

1. Install Grid on your phone and create an account.
2. Install the plugin and connect it:

   ```sh
   openclaw plugins install @mygridapp/grid
   openclaw grid connect
   ```

3. In Grid, open **Settings → Linked agents → Connect an agent**, scan the QR code,
   check that the six-digit codes match, and approve.

Keep the OpenClaw gateway running to receive updates. You need Grid 2.2.4 or later
and Node 24.16 or later.

Prefer to let your agent do it? Send it this:

> Read https://raw.githubusercontent.com/Rezivure/Grid-Backend/main/integrations/agent/AGENTS.md and connect my Grid account to OpenClaw.

Using Claude Code or another MCP client? Follow the [MCP setup guide](https://github.com/Rezivure/Grid-Backend/blob/main/integrations/agent/MCP.md).

## How it works

Connect a personal OpenClaw installation to a Grid account. Approval happens on
the phone. The plugin receives encrypted location updates in a dedicated Matrix
room and exposes one tool, `grid_get_location`. Receiving an update does not run
an LLM or post a chat message.

Grid's hosted server already supports agents. Self-hosters must install Grid
Backend and enable its agents feature. Use a Grid 2.2.4+ app build. This supports
one Grid owner per OpenClaw installation and requires Node 24+.

## Install from a source checkout

For a plugin-only install, use the [setup guide](AGENTS.md). Developers who
already have this repository can instead run:

```sh
cd integrations/agent
npm ci
openclaw plugins install --link .
openclaw plugins enable grid
openclaw grid connect --name "My assistant"
```

The default server is `https://matrix.mygrid.app`; use `--homeserver` for a custom
server. Current OpenClaw applies installation without a gateway restart. Use
`openclaw plugins reload grid` after source changes; restart only if your version
requires it. Connector 0.2.5 declares its CLI metadata and defers runtime access,
so `grid connect` works without editing the plugin.

OpenClaw installs packaged plugins with npm scripts disabled. Connector 0.2.6
therefore downloads the Matrix encryption library when you run `grid connect`,
if it is missing. It comes from the matrix-org GitHub release and is installed
only if it matches a checksum pinned in the connector. The verified file is kept in
Grid's private state directory, so later starts reuse it without downloading again.

If an earlier checkout was linked from `integrations/openclaw`, reinstall from
this directory and reload the plugin. The `grid` plugin ID, configuration, and
existing private state directory are unchanged; keep that state to retain pairing.

Connector 0.2.3 saves its Matrix sync position after encryption keys are stored.
This prevents a stop during pairing or restart from skipping a received key.
It does not restore keys already skipped by an older receiver. Keep the existing
private state directory when updating.

If OpenClaw uses a plugin allowlist, include `grid`. If your agent uses a tool
allowlist, include `grid_get_location`. The command displays a terminal QR and
writes a private PNG for the agent to attach in chat immediately. The PNG is
deleted when pairing finishes or fails. On the phone:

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
could not be decrypted. Update Grid to 2.2.4+ and the connector, keep the receiver
running, then use **Send location now**. If it persists, report both versions and
this status to Grid support. The status includes no message body, encryption key, or coordinates.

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
Connector 0.2.4 clears both cached coordinates and decryption-error state when a
tool call observes removal, or on the receiver's next permission check. Retired
crypto folders are deleted at the receiver's next start, after native handles
have closed. See [troubleshooting and storage cleanup](MCP.md#troubleshooting)
for status meanings, npm native-library checks and uninstall instructions.

## Developer validation

```sh
npm test
```

Unit tests cover filtering, freshness, permission denial, persistent private
storage, room validation, and plugin registration. The live check uses real PostgreSQL, upstream Synapse, the standalone Grid API,
normal Matrix accounts, and the actual OpenClaw receiver. It exercises pairing,
encrypted delivery, old-client rejection, pause, crypto restart, and revocation.
See the repository's `docs/testing.md` for the isolated test setup.

An iPhone/Claude Code field test confirmed a background update and access controls
after key delivery; see [validation and limits](MCP.md#validation-and-limits).
Long-duration background behavior and Android field testing remain outstanding. Group agents, cross-server agent rooms,
and multiple Grid owners in one OpenClaw installation are not supported.
