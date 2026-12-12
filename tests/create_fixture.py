"""Run inside the test API container; credentials go to a private file only."""
import json
import os
from pathlib import Path
import secrets
import urllib.error
import urllib.request
from urllib.parse import quote

config = json.loads(Path('/config/api.json').read_text())
assert config['server_name'].endswith('.test'), 'Refusing a non-test installation'


def call(path, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(config['synapse_url'] + path,
        data=json.dumps(body).encode() if body is not None else None, headers=headers,
        method='GET' if body is None else 'POST')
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
# Match ordinary Grid group creation: it relies on the server default and sets
# the creator's power level explicitly, which room version 12 rejects.
room = call('/_matrix/client/v3/createRoom', {
    'name': 'Grid:Group:0:Compatibility test:' + user,
    'visibility': 'private',
    'initial_state': [
        {'type': 'm.room.encryption', 'state_key': '',
         'content': {'algorithm': 'm.megolm.v1.aes-sha2'}},
        {'type': 'm.room.power_levels', 'state_key': '',
         'content': {'users': {user: 100}, 'users_default': 0,
                     'events_default': 0, 'state_default': 50, 'invite': 100}},
    ],
}, owner['access_token'])
room_path = '/_matrix/client/v3/rooms/' + quote(room['room_id'], safe='')
creation = call(room_path + '/state/m.room.create/', token=owner['access_token'])
assert creation['room_version'] == '11', 'Default rooms must remain compatible with Grid clients'
call(room_path + '/leave', {}, owner['access_token'])
print('PASS: ordinary Grid group creation with explicit creator power levels')
with Path('/tmp/grid-live.json').open('w') as handle:
    os.chmod('/tmp/grid-live.json', 0o600)
    json.dump({'owner': owner, 'homeserver': config['public_url'],
               'auth_url': config['public_url'] + '/_grid/v1'}, handle)
print('Created disposable owner/device fixture; no credentials printed.')
