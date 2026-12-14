# Validation

Run these commands only in a separate disposable checkout. They generate private
synthetic credentials under ignored `runtime/`, use the Compose project
`grid-backend-test`, and expose test services only on loopback ports 55910/55911.
Requirements: Docker Compose 2.24.4+, Python 3, OpenSSL, Node 24+, and npm.

CI also packages the connector by itself, installs its locked production
dependencies, and exercises installation, CLI discovery, hosted-server defaults,
and QR output in an isolated OpenClaw 2026.12.10 profile. This check uses a fake
pairing endpoint and does not access a real Grid account or running gateway.

CI runs the same suite on Synapse 1.165.0 and 1.167.0. To select a base locally,
set `SYNAPSE_BASE_IMAGE=ghcr.io/element-hq/synapse:v1.165.0` in the environment
before building. Use separate disposable databases for each version; do not
downgrade an existing test or production database to switch the test target.

```sh
python3 scripts/configure.py --server-name grid.test --public-host localhost --agents on
python3 tests/prepare_stack.py
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml build
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml up -d postgres synapse
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml run --rm bootstrap
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml up -d --wait grid-api proxy

docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml run --rm --no-deps grid-api \
  sh -c 'pip install -q pytest && python /work/tests/run_api_tests.py'
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml run --rm --no-deps \
  -v "$PWD:/work:ro" -e PYTHONPATH=/work:/opt/grid --entrypoint python synapse \
  /work/tests/test_agent_policy.py

npm --prefix integrations/agent ci
npm --prefix integrations/agent test
for connector in openclaw mcp; do
  docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml exec -T grid-api \
    python /work/tests/create_fixture.py
  docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml cp \
    grid-api:/tmp/grid-live.json runtime/live.json
  NODE_EXTRA_CA_CERTS="$PWD/runtime/test-tls/cert.pem" \
    GRID_AGENT_TEST_FIXTURE="$PWD/runtime/live.json" \
    GRID_AGENT_TEST_CONFIG="$PWD/runtime/api.json" GRID_AGENT_TEST_PROJECT=grid-backend-test \
    GRID_AGENT_TEST_CONNECTOR="$connector" node integrations/agent/test/live-matrix.js
done
```

To also test the actual Grid Mobile sender libraries, install Dart 3.11.3 and Rust,
then run the same flow with the Dart fixture. CI runs both senders against both
supported Synapse versions; a Rust-to-Rust test alone cannot detect Dart crypto
compatibility problems.

```sh
bash tests/prepare_dart_phone.sh
for connector in openclaw mcp; do
  docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml exec -T grid-api \
    python /work/tests/create_fixture.py
  docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml cp \
    grid-api:/tmp/grid-live.json runtime/live.json
  NODE_EXTRA_CA_CERTS="$PWD/runtime/test-tls/cert.pem" \
    GRID_AGENT_TEST_FIXTURE="$PWD/runtime/live.json" GRID_AGENT_TEST_CONNECTOR="$connector" \
    GRID_DART_EXECUTABLE="$(command -v dart)" \
    GRID_DART_PACKAGES="$PWD/integrations/agent/test/dart_phone/.dart_tool/package_config.json" \
    GRID_DART_CRYPTO_LIBRARY="$PWD/runtime/dart-crypto/target/debug/" \
    node integrations/agent/test/live-matrix.js
done
```

The Dart fixture pins Matrix 4.0.0 and vodozemac 0.5.0, matching Grid Mobile 2.2.3.
Keep these pins and the native archive checksum in `tests/prepare_dart_phone.sh`
aligned when the app upgrades crypto. All location values are synthetic; no phone
or production account is used. The fixture trusts only its disposable local CA.

The disposable test configuration enables public registration to verify that
ordinary accounts work and reserved agent usernames are rejected. The normal
installer keeps public registration off.

The fixture also checks ordinary Grid group creation with explicit creator power
levels and the server's default room version, guarding against a room-v12 regression.

The live test uses real Synapse and PostgreSQL and the shared Matrix Rust crypto
receiver. It runs through both the OpenClaw pairing entry point and the MCP CLI /
stdio tool, verifying encrypted delivery, rejection of legacy unmarked sends,
pause, crypto restart, and invalidation of revoked bot tokens. API tests exercise
ownership, expiry, concurrency, permission denial, cleanup, and secret handling.
The Synapse policy tests intentionally skip in the API-only environment and must
also run inside the Synapse image, as shown above.

Also verify the operator toggle: with an active connection, turn agents off and
restart the API. New pairing and Matrix sends must fail; the plugin must return
no coordinates; owner removal must still work. Turn it on and verify only links
with their own permission enabled resume. Check that public `/internal/*` and
`/_synapse/admin/*` paths return 404.

MCP unit tests also exercise legacy and modern protocol negotiation, strict tool
arguments, corrupted private state, and closing stdin before initialization.
Manually verify tool discovery and invocation in target agent applications before
claiming client-specific certification; documented setup examples alone do not
establish that a desktop application was tested.

Clean up only the disposable project and its test volumes:

```sh
docker compose -p grid-backend-test -f compose.yaml -f tests/compose.yaml down -v
```

On an older ARM Docker VM, the upstream image's OpenSSL CPU detection may exit
with `Illegal instruction` during startup. Updating Docker/the VM is the first
step. Local ARM validation also used `OPENSSL_armcap=0` on the Synapse service
to work around that VM issue; it is not a default deployment setting. Linux CI
validates the normal image without this override.

Before an app release, test physical iOS and Android camera approval/cancel,
locked-phone updates, per-agent/global/home pause, offline removal/retry, and
force-quit/relaunch. A simulated phone cannot verify OS background behavior.
Before a server release, also exercise an existing-server upgrade, all workers
in a worker deployment, and an isolated backup restoration.
