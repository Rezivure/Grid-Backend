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
# Test the namespace guard through real client registration, not only an admin API.
synapse['enable_registration'] = True
synapse['enable_registration_without_verification'] = True
(runtime / 'homeserver.yaml').write_text(json.dumps(synapse, indent=2))
tls = runtime / 'test-tls'
tls.mkdir(mode=0o700, exist_ok=True)
subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
                '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
                '-keyout', str(tls / 'key.pem'), '-out', str(tls / 'cert.pem')], check=True,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
(tls / 'key.pem').chmod(0o600)
proxy = (root / 'deploy/Caddyfile').read_text().replace('{$GRID_PUBLIC_HOST} {',
    'https://localhost {\n    tls /tls/cert.pem /tls/key.pem', 1)
(runtime / 'TestCaddyfile').write_text(proxy)
