"""Create a private service-admin token on a new installation; never print it."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import urllib.request


def main():
    root = Path('/config')
    api = json.loads((root / 'api.json').read_text())
    config = json.loads((root / 'bootstrap.json').read_text())
    output = root / 'admin-token'
    if output.exists():
        raise SystemExit('Service token already exists. No credentials changed.')

    def call(path, body=None):
        request = urllib.request.Request(api['synapse_url'] + path,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    password = secrets.token_urlsafe(48)
    nonce = call('/_synapse/admin/v1/register')['nonce']
    payload = '\0'.join([nonce, config['username'], password, 'admin']).encode()
    mac = hmac.new(config['registration_secret'].encode(), payload, hashlib.sha1).hexdigest()
    call('/_synapse/admin/v1/register', {
        'nonce': nonce, 'username': config['username'], 'password': password, 'admin': True, 'mac': mac,
    })
    session = call('/_matrix/client/v3/login', {
        'type': 'm.login.password', 'identifier': {'type': 'm.id.user', 'user': config['username']},
        'password': password, 'device_id': 'GRID_BACKEND_SERVICE',
    })
    with output.open('x') as handle:
        os.chmod(output, 0o600)
        handle.write(session['access_token'])
    # Keep the host operator able to back up a token written by container root.
    owner = (root / 'api.json').stat()
    os.chown(output, owner.st_uid, owner.st_gid)
    print('Service account created; token saved privately. Start grid-api and the proxy next.')


if __name__ == '__main__':
    main()
