# Optional modules

Grid uses Synapse's module system and ordinary API routes. There is no dynamic
plugin downloader or separate module framework. The initial module is
`grid_synapse.agent_policy.AgentRoomPolicy`.

For another feature:

1. Add its Python module under `grid_synapse/`, with documented configuration.
2. Register it explicitly in the deployment's Synapse `modules` list.
3. If it needs an API or durable state, add routes and versioned migrations to
   `grid_api/`. Keep its tables separate from Synapse's schema.
4. Add a named capability to `GET /_grid/v1/capabilities` and a feature toggle.
5. Test enabled, disabled, upgrade, and outage behavior in real Synapse before
   publishing a compatible pair of images. Install on every relevant worker.

Feature toggles must distinguish disabling user-facing functionality from
removing safety enforcement. For agents, `agents_enabled: false` disables new
pairing and all agent sends, while the policy remains loaded and owners retain
management/removal access. Existing per-agent permissions are preserved.

The agent module currently uses Synapse's experimental `check_event_allowed`
callback because it receives the room state used to enforce immutable room
metadata. Upstream recommends the spam checker interface for general rejection;
moving there requires verifying equivalent state/creation/membership guarantees.
Do not replace the hook without those tests. CI covers Synapse 1.165.0 and 1.167.0.

Agent clients create room version 11 explicitly for their owner power levels.
The starter also defaults ordinary rooms to version 11: existing Grid clients
set creator power levels explicitly, which version 12 rejects. Existing rooms
retain their version. Change this default only after validating all clients.

The policy reserves `grid_agent_` usernames from normal client registration.
Administrators must not manually create accounts in that namespace. Accounts
created by this service are disposable agent accounts, not human identities.

Module code executes inside Synapse with server privileges. Install trusted
code, pin releases, and review configuration. Keep module policy credentials and
the API's temporary-session encryption key distinct from user-login credentials.
