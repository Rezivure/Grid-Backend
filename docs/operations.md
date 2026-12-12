# Operations

## Configuration

`runtime/api.json` is mounted as `/config/api.json` (override with `GRID_CONFIG`).
It contains `server_name`, HTTPS `public_url`, trusted internal `synapse_url`,
`database_url`, `admin_token_file`, `session_secret`, `policy_secret`, and boolean
`agents_enabled`. Use independent random values of at least 32 characters for the
two secrets. The policy secret must match Synapse's module `shared_secret`.

Each Grid API process starts with one PostgreSQL connection and uses at most
five. Include every API replica, Synapse process, and other service when budgeting
the database's available connections; reserved administrative slots do not count
as application capacity.

The API verifies owner access tokens only against its configured Synapse. It
rejects guests, agent identities, and users from a different server-name domain.
It never discovers an authentication destination from a QR code. The privileged
service token stays on the server; the agent receives only its own device token.

Expose only `/_grid/v1/*`, Matrix client/federation paths, and necessary Synapse
client paths. **Do not expose `/internal/*`, `/_synapse/admin/*`, database ports,
or replication listeners.** Configure forwarded headers only from your trusted
proxy so per-client rate limits cannot be spoofed. The supplied Compose setup
publishes only Caddy, which sets the forwarding headers.

The starter deliberately has one Synapse process. For a worker deployment, use
the same image and module configuration on every process that accepts client
events. Route capability and client requests consistently. A single capability
response does not prove that all workers have the guard.

## Existing servers and delegation

Do not run the fresh installer over an existing server. Back up its database,
signing keys, media, configuration, and secrets first. Keep `server_name` unchanged.

1. Build the Grid Synapse image against the supported upstream version. Check
   Synapse's upgrade notes before changing the base version.
2. Keep your existing Synapse configuration/data and add only the module entry:

   ```yaml
   modules:
     - module: grid_synapse.agent_policy.AgentRoomPolicy
       config:
         policy_url: "http://grid-api:8000"
         shared_secret: "<your independent policy secret>"
   ```

3. Create a separate Grid API database/role and mount its JSON configuration.
   Set `agents_enabled: false`. Provision a dedicated Synapse administrator and
   store its token in the configured private file. The fresh-install bootstrap
   script is not a migration tool and must not reset an existing admin account.
4. Add the API proxy route, deploy the guard everywhere, verify the capability
   and protected-room tests, and only then enable agents.

If Matrix IDs use `example.org` and the client endpoint is `matrix.example.org`,
set those separately in `server_name` and `public_url`. Serve
`https://example.org/.well-known/matrix/client` pointing to that client URL, and
the server discovery document pointing to `matrix.example.org:443` when using
federation. The starter proxy serves these documents on its configured public
host; an independent user-ID domain needs its own discovery configuration.

Existing agent records from a different implementation need an explicit data
migration and compatible clients. Changing API URLs alone does not move existing
pairings or the plugin's stored server address. Revoking/re-pairing is the simple
initial migration path when there are only test connections.

## Backups and restore

Keep encrypted backups outside the server. Back up all of:

- Both PostgreSQL databases (or a consistent full PostgreSQL dump).
- The Synapse volume, especially its signing key and media.
- `runtime/`, including the API encryption/policy secrets and service token.

For a small installation, stop writers during a backup:

```sh
mkdir -p backups
chmod 700 backups
docker compose stop proxy grid-api synapse
umask 077
docker compose exec -T postgres pg_dumpall -U postgres > backups/postgres.sql
docker compose run --rm --no-deps --entrypoint tar synapse \
  -C /data -czf - . > backups/synapse.tar.gz
tar -czf backups/runtime.tar.gz runtime .env
docker compose up -d
```

Protect the resulting archives as credentials. For a restore, stop all writers,
restore the SQL into a clean matching PostgreSQL installation, restore the
Synapse volume and `runtime/` with their original permissions, and start services
in the same bootstrap order without creating another service account. Verify
signing identity, login, old-room decryption, and agent revocation. Test restores
on an isolated host before relying on a backup procedure in production.

## Updates and rollback

Adding the Grid module does not require jumping to the newest Synapse release.
Choose a tested base and pin the same image on the main process, init containers,
and all workers. `latest` can leave processes on different releases after restarts.
Build with `SYNAPSE_BASE_IMAGE` to select the base in Compose. The release workflow
also publishes a `-synapse1.165.0` image-tag variant alongside the default 1.167.0
image; the standalone API uses the normal release tag. Verify the variant exists
for your chosen Grid release before deployment; v0.1.0 predates these variants.

Keep `default_room_version: "11"` for existing Grid clients. Version 12 changes
creator power-level rules and can break their normal group creation. This setting
does not rewrite existing rooms or pin the Synapse software version.

Pin a released source tag and compatible image pair. Back up first, review
database migrations, then build/pull the release. Keep new enrollment disabled
until the API and all Synapse workers are upgraded and verified. Synapse schema
upgrades are not generally reversible by just running an older image.

An API/database outage denies agent sends and plugin location reads; normal
Matrix rooms continue. Restore availability without bypassing permission checks.
For a feature rollback, turn agents off and retain the guard. Removing the module
while protected rooms remain would allow legacy clients to bypass enforcement.

The operator toggle does not erase data already received by an agent. Mobile
OS permissions, connectivity, and background execution still determine freshness.
