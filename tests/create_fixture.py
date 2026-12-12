"""Run inside the test API container; credentials go to a private file only."""
import json
import os
from pathlib import Path
import secrets
import urllib.error
import urllib.request

config = json.loads(Path('/config/api.json').read_text())
assert config['server_name'].endswith('.test'), 'Refusing a non-test installation'
admin = Path(config['admin_token_file']).read_text().strip()


def call(path, body, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(config['synapse_url'] + path,
        data=json.dumps(body).encode(), headers=headers,
        method='PUT' if '/admin/v2/users/' in path else 'POST')
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


try:
    call('/_matrix/client/v3/register', {
        'username': 'grid_agent_' + secrets.token_hex(16),
        'password': secrets.token_urlsafe(32), 'auth': {'type': 'm.login.dummy'},
    })
except urllib.error.HTTPError as error:
    assert error.code == 429, 'Reserved namespace must be denied by the policy'
else:
    raise AssertionError('Client registration bypassed the reserved agent namespace')

user = '@test_owner_' + secrets.token_hex(8) + ':' + config['server_name']
password = secrets.token_urlsafe(32)
call('/_matrix/client/v3/register', {
    'username': user[1:].split(':', 1)[0], 'password': password,
    'auth': {'type': 'm.login.dummy'},
})
owner = call('/_matrix/client/v3/login', {
    'type': 'm.login.password', 'identifier': {'type': 'm.id.user', 'user': user},
    'password': password, 'device_id': 'TEST_PHONE',
})
with Path('/tmp/grid-live.json').open('w') as handle:
    os.chmod('/tmp/grid-live.json', 0o600)
    json.dump({'owner': owner, 'homeserver': config['public_url'],
               'auth_url': config['public_url'] + '/_grid/v1'}, handle)
print('Created disposable owner/device fixture; no credentials printed.')
