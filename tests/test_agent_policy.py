"""Run in the Synapse image with `python test_synapse_agent_policy.py`.

The standalone API does not require Synapse; these tests skip outside a Synapse env.
"""
import unittest
from types import SimpleNamespace

try:
    from grid_synapse.agent_policy import AgentRoomPolicy, MARKER
except ModuleNotFoundError as error:
    if not error.name.startswith(('twisted', 'synapse')):
        raise
    AgentRoomPolicy = None
    MARKER = 'app.mygrid.agent'


class FakeApi:
    def __init__(self):
        self.http_client = self
        self.calls = []
        self.allowed = True
        self.offline = False

    def register_spam_checker_callbacks(self, **kwargs):
        self.registration = kwargs['check_registration_for_spam']

    def register_third_party_rules_callbacks(self, **kwargs):
        self.callback = kwargs['check_event_allowed']

    def register_web_resource(self, path, resource):
        pass

    async def post_json_get_json(self, url, body, headers):
        if self.offline:
            raise OSError('offline')
        self.calls.append((url, body, headers))
        return {'allowed': self.allowed}


@unittest.skipIf(AgentRoomPolicy is None, 'Run policy tests in the Synapse environment')
class AgentPolicyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = FakeApi()
        self.policy = AgentRoomPolicy({'policy_url': 'https://auth.test', 'shared_secret': 'test-secret'}, self.api)
        self.id = 'a' * 32
        self.owner = '@alice:test'
        self.bot = f'@grid_agent_{self.id}:test'
        self.marker = {'id': self.id, 'owner': self.owner, 'agent_user_id': self.bot}
        self.state = {(MARKER, ''): SimpleNamespace(content=self.marker)}

    def event(self, kind='m.room.encrypted', content=None, state_key=None, sender=None):
        return SimpleNamespace(type=kind, content=content or {}, sender=sender or self.owner,
                               state_key=state_key, is_state=lambda: state_key is not None, room_id='!room:test')

    async def test_regular_rooms_are_unchanged(self):
        self.assertEqual(await self.policy.check_event_allowed(self.event(), {}), (True, None))
        self.assertEqual(self.api.calls, [])

    async def test_reserved_namespace_blocks_clients_but_allows_internal_provisioning(self):
        from synapse.spam_checker_api import RegistrationBehaviour
        self.assertEqual(await self.policy.check_registration(None, 'grid_agent_test', [('client', '127.0.0.1')]),
                         RegistrationBehaviour.DENY)
        self.assertEqual(await self.policy.check_registration(None, 'grid_agent_test', [], 'sso'),
                         RegistrationBehaviour.DENY)
        self.assertEqual(await self.policy.check_registration(None, 'grid_agent_test', []),
                         RegistrationBehaviour.ALLOW)
        self.assertEqual(await self.policy.check_registration(None, 'alice', [('client', '127.0.0.1')]),
                         RegistrationBehaviour.ALLOW)

    async def test_marker_requires_local_private_room_and_correct_bot(self):
        event = self.event(MARKER, self.marker, '')
        state = {('m.room.create', ''): SimpleNamespace(content={'m.federate': False})}
        self.assertEqual(await self.policy.check_event_allowed(event, state), (True, None))
        self.assertEqual(await self.policy.check_event_allowed(event, {}), (False, None))
        state[('m.room.create', '')].content['m.federate'] = True
        self.assertEqual(await self.policy.check_event_allowed(event, state), (False, None))

    async def test_legacy_plaintext_and_wrong_sender_never_call_backend(self):
        for event in [self.event(), self.event('m.room.message', {MARKER: self.id}),
                      self.event(content={MARKER: self.id}, sender=self.bot)]:
            self.assertEqual(await self.policy.check_event_allowed(event, self.state), (False, None))
        self.assertEqual(self.api.calls, [])

    async def test_only_metadata_goes_to_backend_and_pause_outage_deny(self):
        event = self.event(content={MARKER: self.id, 'ciphertext': 'must-not-leave-matrix'})
        self.assertEqual(await self.policy.check_event_allowed(event, self.state), (True, None))
        self.assertEqual(self.api.calls[0][1], {'id': self.id, 'room_id': '!room:test', 'sender': self.owner})
        self.api.allowed = False
        self.assertEqual(await self.policy.check_event_allowed(event, self.state), (False, None))
        self.api.offline = True
        self.assertEqual(await self.policy.check_event_allowed(event, self.state), (False, None))

    async def test_marker_cannot_be_removed_or_redirected(self):
        for content in [{}, {**self.marker, 'id': 'b' * 32}]:
            self.assertEqual(await self.policy.check_event_allowed(self.event(MARKER, content, ''), self.state), (False, None))
        self.assertEqual(await self.policy.check_event_allowed(self.event('m.room.redaction'), self.state), (False, None))

    async def test_third_members_blocked_but_revocation_membership_can_leave(self):
        for membership, expected in [('invite', False), ('join', False), ('leave', True), ('ban', True)]:
            event = self.event('m.room.member', {'membership': membership}, '@third:test')
            self.assertEqual(await self.policy.check_event_allowed(event, self.state), (expected, None))
        self.assertEqual(await self.policy.check_event_allowed(
            self.event('m.room.member', {'membership': 'join'}, self.bot, sender=self.bot), self.state), (True, None))


if __name__ == '__main__':
    unittest.main()
