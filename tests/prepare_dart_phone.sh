#!/usr/bin/env bash
# Build the native plugin matching Grid Mobile's pinned Dart crypto dependency.
set -euo pipefail
cd "$(dirname "$0")/.."
(cd integrations/agent/test/dart_phone && dart pub get)
mkdir -p runtime/dart-crypto
curl --fail --silent --show-error --location https://pub.dev/api/archives/flutter_vodozemac-0.5.0.tar.gz -o runtime/dart-crypto/plugin.tar.gz
python3 - <<'PYTHON'
import hashlib
from pathlib import Path
archive = Path('runtime/dart-crypto/plugin.tar.gz')
assert hashlib.sha256(archive.read_bytes()).hexdigest() == 'ef4c3580a7f2fe8eebb7602c6cba593a42b4a5e5466c372a022f77ccc14914a5', 'Unexpected native plugin archive'
PYTHON
tar -xzf runtime/dart-crypto/plugin.tar.gz -C runtime/dart-crypto
cargo build --locked --manifest-path runtime/dart-crypto/rust/Cargo.toml --target-dir runtime/dart-crypto/target
