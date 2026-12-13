"""Configure local HTTPS for a disposable .test installation."""
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
runtime = root / 'runtime'
config = json.loads((runtime / 'api.json').read_text())
assert config['server_name'].endswith('.test'), 'Refusing a non-test installation'
config['public_url'] = 'https://localhost:55910'
(runtime / 'api.json').write_text(json.dumps(config, indent=2))
synapse = json.loads((runtime / 'homeserver.yaml').read_text())
synapse['public_baseurl'] = 'https://localhost:55910/'
# Disposable accounts are created repeatedly by both sender SDKs.
synapse['bcrypt_rounds'] = 4
synapse['rc_login'] = {kind: {'per_second': 100, 'burst_count': 1000}
                       for kind in ('address', 'account', 'failed_attempts')}
synapse['rc_registration'] = {'per_second': 100, 'burst_count': 1000}
# Test the namespace guard through real client registration, not only an admin API.
synapse['enable_registration'] = True
synapse['enable_registration_without_verification'] = True
(runtime / 'homeserver.yaml').write_text(json.dumps(synapse, indent=2))
tls = runtime / 'test-tls'
tls.mkdir(mode=0o700, exist_ok=True)
# Use a proper CA and leaf: Dart correctly rejects a CA certificate used as a server leaf.
def openssl(*args):
    subprocess.run(['openssl', *args], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
        '-subj', '/CN=Grid disposable test CA',
        '-addext', 'basicConstraints=critical,CA:TRUE',
        '-addext', 'keyUsage=critical,keyCertSign,cRLSign',
        '-keyout', str(tls / 'ca-key.pem'), '-out', str(tls / 'ca.pem'))
openssl('req', '-new', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=localhost',
        '-keyout', str(tls / 'key.pem'), '-out', str(tls / 'leaf.csr'))
(tls / 'leaf.ext').write_text(
    'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n'
    'extendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n')
openssl('x509', '-req', '-in', str(tls / 'leaf.csr'), '-CA', str(tls / 'ca.pem'),
        '-CAkey', str(tls / 'ca-key.pem'), '-CAcreateserial', '-days', '2',
        '-extfile', str(tls / 'leaf.ext'), '-out', str(tls / 'leaf.pem'))
(tls / 'cert.pem').write_text((tls / 'leaf.pem').read_text() + (tls / 'ca.pem').read_text())
for name in ('key.pem', 'ca-key.pem'):
    (tls / name).chmod(0o600)
proxy = (root / 'deploy/Caddyfile').read_text().replace('{$GRID_PUBLIC_HOST} {',
    'https://localhost {\n    tls /tls/cert.pem /tls/key.pem', 1)
(runtime / 'TestCaddyfile').write_text(proxy)
