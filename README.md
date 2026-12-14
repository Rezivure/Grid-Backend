# Grid Backend

**Connecting an agent to an existing Grid account?** Give OpenClaw the
[agent setup guide](integrations/agent/AGENTS.md), or use the
[MCP guide](integrations/agent/MCP.md). Grid's hosted users need only the connector,
not the server deployment below.

Run your own Matrix homeserver with optional Grid features. This distribution
uses **upstream Synapse**, with a small Grid module and a standalone pairing API.
It does not fork Synapse and does not require an account with a hosted Grid service.

The first optional feature is **agent location sharing**: scan an agent's QR code
in Grid, approve it, and share encrypted location updates in a private Matrix
room. Pause or revoke access from the app. Ordinary Matrix accounts and rooms
continue to work when agents are disabled.

This is an initial release. Agent linking requires a compatible Grid app build
and a compatible agent connector (MCP or OpenClaw). An older app will not gain the
feature just by installing this server. See [compatibility and upgrades](docs/operations.md).

## Create a server

You need a Linux machine or VPS with Docker Engine, Docker Compose v2, Python 3,
and a DNS hostname you control. Start with 2 CPU cores, 2 GB RAM, and persistent
disk space; actual requirements depend on users and media. Open inbound TCP 80
and 443. Point the hostname's DNS A/AAAA records at the machine; only publish an
AAAA record if IPv6 actually reaches it. Caddy obtains and renews HTTPS certificates.

Choose the server name carefully: it becomes the permanent domain in Matrix user
IDs, such as `@alice:matrix.example.org`. **Do not change it after creating users.**
Do not point this fresh-install procedure at an existing database or data volume.

```sh
git clone https://github.com/Rezivure/Grid-Backend.git
cd Grid-Backend
python3 scripts/configure.py --server-name matrix.example.org
docker compose build
docker compose up -d postgres synapse
docker compose run --rm bootstrap
docker compose up -d grid-api proxy
```

Configuration and random credentials are written to ignored, private files under
`runtime/`. The bootstrap step creates an internal service administrator and
saves its token to a file without printing it. Keep that directory private and
back it up securely. No database, admin API, or replication port is published.
No hosted telemetry endpoint is configured.

Create your own account using Synapse's interactive command:

```sh
docker compose exec synapse register_new_matrix_user \
  -c /data/homeserver.yaml http://localhost:8008
```

Choose a username and password when prompted. Create a normal, non-admin account
for daily use. Public registration is off by default; repeat the command to add
trusted users. Then choose a custom homeserver in Grid and sign in using
`https://matrix.example.org`. A Matrix client such as Element can also use this server.

Check that the services are running:

```sh
docker compose ps
curl https://matrix.example.org/_matrix/client/versions
curl https://matrix.example.org/_grid/v1/capabilities
```

If the Matrix user-ID domain and HTTPS host differ, pass `--public-host` when
configuring and serve Matrix discovery on the user-ID domain too. See
[deployment configuration](docs/operations.md#existing-servers-and-delegation).

## Turn agent sharing on or off

Agents start **off**. Once the server is healthy:

```sh
python3 scripts/configure.py --agents on
docker compose restart grid-api
```

Install the [Grid agent connector](integrations/agent/README.md) on the computer
or server running your agent. For a local MCP client, follow the
[MCP setup guide](integrations/agent/MCP.md) and pair in your terminal:

```sh
cd integrations/agent
npm ci
node cli.js connect --homeserver https://matrix.example.org --name "My assistant"
```

Configure your MCP client to launch `node /absolute/path/to/cli.js serve` with
the same private state directory. Keep that process running to receive updates.
For OpenClaw, install its plugin and use:

```sh
openclaw grid connect --homeserver https://matrix.example.org --name "My assistant"
```

In Grid, open **Settings → Linked agents → Connect an agent**, scan the QR code,
compare the displayed confirmation code, and approve. The phone and agent must
use the same homeserver. The QR contains only an opaque pairing ID; the agent's
claim secret stays on its computer. The agent gets its own Matrix account/device.

To disable agent sharing for the installation:

```sh
python3 scripts/configure.py --agents off
docker compose restart grid-api
```

This blocks new pairings and location sends and makes the connectors withhold cached
coordinates. Owners can still list, pause, and remove existing links. Re-enabling
restores links that were individually enabled. The Synapse guard stays loaded so
existing agent rooms cannot bypass the disabled feature. Do not remove the guard
while those rooms remain. Disabling or removing access cannot erase copies an
agent already received.

## What is included

| Component | Responsibility |
| --- | --- |
| Upstream Synapse + `grid_synapse` | Matrix accounts, encrypted delivery, agent-room protection, reserved agent usernames |
| `grid_api` | Pairing, owner verification, permissions, agent account/device lifecycle |
| PostgreSQL | Separate databases/roles for Synapse and Grid metadata |
| Caddy | HTTPS and public routing on one hostname |
| MCP connector and OpenClaw plugin | Receive encrypted locations and expose `grid_get_location` |

The API stores pairing and permission metadata, not location coordinates.
Locations travel encrypted through Matrix. The connectors return the last shared
location with its age; they cannot guarantee live GPS or wake the phone.

The starter enables normal Matrix federation; **agent rooms themselves never
federate** and have only one owner and one agent. Standard Synapse password login
must be available for creating bot device sessions. Matrix Authentication Service
and configurations disabling password login are not supported by this release.

Other Grid features, map services, push gateways, and billing are outside this
package. This does not prevent using independently configured services.

## Maintaining and extending the deployment

- [Configuration, existing servers, backup, upgrades, and rollback](docs/operations.md)
- [Adding optional modules](docs/modules.md)
- [Validation and release checks](docs/testing.md)

Published deployments should pin compatible image versions. The Compose starter
builds from the checked-out source so a checkout alone is sufficient; it also
accepts `GRID_SYNAPSE_IMAGE` and `GRID_API_IMAGE` for released images. Kubernetes
deployments can consume the same images and mount the documented configuration.

Licensed under [AGPL-3.0](LICENSE). Synapse retains its upstream license and source.
