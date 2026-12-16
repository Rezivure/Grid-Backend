# Connect Grid to OpenClaw

Follow this guide when the user asks you to connect their Grid account. Complete
the computer-side setup yourself. The user should only need to scan the QR and
approve on their phone. Install the **agent plugin only**; Grid already runs the
hosted backend at `https://matrix.mygrid.app`.

## Use the existing installation

- Use the OpenClaw profile serving this conversation. Preserve its configuration,
  plugin/tool allowlists, and any existing Grid pairing or private state.
- Use Node 24.16+ (the current Node 24 LTS release is suitable), npm, and current
  OpenClaw. Check the gateway uses the same supported Node installation.
- Default to `https://matrix.mygrid.app`. Ask for a server only if the user says
  they self-host or uses another Grid server. Never ask for a Grid password or
  account token; approval happens in the phone app. Use Grid 2.2.4 or later.
- If `grid_get_location` already returns `last_known`, `paused`,
  `waiting_for_location`, or `decryption_failed`, the account is already linked.
  Verify or troubleshoot that connection instead of creating another one.
  After any plugin update, skip the QR section and verify the existing link.

## Install the plugin-only download

Release: **0.2.7**. This archive contains the connector and its dependency lockfile,
not a backend deployment. No Git clone, Docker, database, or server setup is needed.
Use a persistent directory; OpenClaw will load the plugin from it.

```sh
GRID_PLUGIN_DIR="${OPENCLAW_STATE_DIR:-$HOME/.openclaw}/tools/grid-agent/0.2.7"
mkdir -p "$GRID_PLUGIN_DIR"
chmod 700 "$GRID_PLUGIN_DIR"
cd "$GRID_PLUGIN_DIR"
curl --fail --location --proto '=https' --tlsv1.2 \
  https://github.com/Rezivure/Grid-Backend/releases/download/agent-v0.2.7/grid-agent-0.2.7.tgz \
  --output grid-agent-0.2.7.tgz
curl --fail --location --proto '=https' --tlsv1.2 \
  https://github.com/Rezivure/Grid-Backend/releases/download/agent-v0.2.7/SHA256SUMS \
  --output SHA256SUMS
shasum -a 256 -c SHA256SUMS
tar -xzf grid-agent-0.2.7.tgz --strip-components=1
npm ci --omit=dev
node -e 'require("@matrix-org/matrix-sdk-crypto-nodejs"); console.log("Grid encryption ready")'
openclaw plugins install --link "$GRID_PLUGIN_DIR"
openclaw plugins enable grid
```

On platforms without `shasum`, use `sha256sum -c SHA256SUMS`. If the versioned
directory already contains an installation, inspect and reuse it rather than
overwriting local changes. Follow OpenClaw's own install approvals. If an
allowlist is configured, add only `grid` and `grid_get_location` as appropriate.
For a local-source warning, review this verified package and rerun the same
install with `--force` to acknowledge that source. Do not change global trust
policy or use `--force` to overwrite unrelated plugins.
If OpenClaw requires capability consent, review the manifest's `grid_get_location`
tool and use `--accept-capabilities` for this requested Grid installation only,
subject to the user's and host's approval rules. Phone approval is still required
before any location can be read.

The package permits the pinned Matrix crypto library's install script; it
downloads the native library from the matrix-org GitHub release. A normal
`npm ci` handles this without a separate interactive script-approval step. If
an operator's policy disables scripts, respect that policy and explain the
specific missing library; do not enable all install scripts globally.

Current OpenClaw applies plugin installation and enablement to the running
gateway. **Do not unconditionally restart the gateway** and interrupt this chat.
Check `openclaw gateway status --deep --require-rpc` and
`openclaw plugins inspect grid --runtime --json`. After replacing source files,
use `openclaw plugins reload grid`. Restart only if the installed OpenClaw version
explicitly requires it; resume this setup after it returns, without repeating
installation or losing an existing pairing. The plugin registers `grid connect`
and `grid_get_location`; no source patches should be necessary.

## Show the QR immediately

```sh
openclaw grid connect
```

The command defaults to Grid's hosted server and the name `OpenClaw`. Optional:
`--name "My assistant"`; for self-hosting, add `--homeserver https://matrix.example.org`.

Run it as a background/continuing command with early output, since it waits for
approval. **Do not wait for the command to finish before showing the QR.** Its
output contains a terminal QR, `QR image: <private PNG path>`, a six-digit
comparison code, and an expiry time. The PNG is in the active OpenClaw profile's
`media/grid` folder, which is allowed for chat attachments. Immediately attach it in this chat
using the channel's image/media capability. If images are unavailable, show the
complete terminal QR in a fixed-width block. Do not merely tell the user it is
in a terminal session they cannot see, and never invent or redraw the code.

Tell the user: **Grid → Settings → Linked agents → Connect an agent → scan →
compare the six-digit code → approve**. Show the comparison code alongside the
QR. Codes expire after five minutes. If the code expires while the user is still
trying to connect, rerun the command and immediately show the new code. Preserve
any approved connection; do not remove or re-pair it automatically.

Monitor the command until it reports linking complete; a separate “done” message
from the user is unnecessary. The PNG is removed when pairing completes or fails.

## Verify a real location, then finish

Call `grid_get_location` once the link is approved. Pairing success proves
permission, **not delivery**. A `last_known` result proves that a location was
received and decrypted. Report its capture time, age, and accuracy; call it stale
if `stale` is true. Don't claim a fresh update arrived if only an old fix is cached.

If still waiting, check again a few times for up to a minute. If no fix arrives,
ask the user to tap **Send location now** in the linked agent's page. Respect
global/home pause and location permissions; do not change their privacy settings.
For `decryption_failed`, check the app and connector versions and request one new
send with the receiver running. If it persists, report that exact status and
versions; do not silently patch source, repeatedly re-pair, or claim success.

Once a location is confirmed, leave the connection in place and finish. The
gateway's receiver continues without repeated LLM calls or a polling task. Don't
run pause/removal tests or save coordinates to agent memory unless the user asks.
Explain that they can pause or remove access in Grid's Linked agents settings.

For details and other tool statuses, see [README.md](README.md) and
[MCP.md](MCP.md). Never print credentials, encryption keys, or session files.
