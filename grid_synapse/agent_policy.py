"""Synapse module protecting dedicated agent rooms, including from old clients.

Install on every Synapse process that handles client events. No event content,
coordinates, owner credentials, or ciphertext is sent to the Grid API.
"""
import hashlib
import re
from synapse.spam_checker_api import RegistrationBehaviour

from twisted.web.resource import Resource

MARKER = 'app.mygrid.agent'


class Capability(Resource):
    isLeaf = True

    def render_GET(self, request):
        request.setHeader(b'Content-Type', b'application/json')
        return b'{"version":1}'


class AgentRoomPolicy:
    @staticmethod
    def parse_config(config):
        if not config.get('policy_url', '').startswith(('https://', 'http://')):
            raise ValueError('Agent policy_url must be an absolute trusted Grid API URL.')
        if not config.get('shared_secret'):
            raise ValueError('Agent policy requires a separate policy secret.')
        return config

    def __init__(self, config, api):
        self.api = api
        self.url = config['policy_url'].rstrip('/') + '/internal/agent-send-policy'
        self.token = hashlib.sha256(b'grid-agent-policy\0' + config['shared_secret'].strip().encode()).hexdigest()
        api.register_spam_checker_callbacks(check_registration_for_spam=self.check_registration)
        api.register_third_party_rules_callbacks(check_event_allowed=self.check_event_allowed)
        api.register_web_resource('/_synapse/client/grid-agent-policy', Capability())

    async def check_registration(self, email_threepid, username, request_info, auth_provider_id=None):
        # Synapse's admin provisioning omits request_info; client registration
        # always supplies its request IP, and SSO identifies its provider.
        if (username and username.lower().startswith('grid_agent_') and
                (request_info or auth_provider_id)):
            return RegistrationBehaviour.DENY
        return RegistrationBehaviour.ALLOW

    async def check_event_allowed(self, event, state_events):
        previous = state_events.get((MARKER, ''))
        if previous is None:
            if event.type != MARKER:
                return True, None
            marker = event.content
            identifier, owner = marker.get('id', ''), marker.get('owner', '')
            creation = state_events.get(('m.room.create', ''))
            valid = (isinstance(identifier, str) and isinstance(owner, str) and
                     re.fullmatch('[a-f0-9]{32}', identifier) is not None and
                     owner == event.sender and ':' in owner and
                     marker.get('agent_user_id') == f'@grid_agent_{identifier}:{owner.split(":", 1)[1]}' and
                     creation is not None and creation.content.get('m.federate') is False)
            return valid, None

        marker = previous.content
        if event.is_state():
            if event.type == MARKER:
                return event.sender == marker['owner'] and dict(event.content) == dict(marker), None
            if event.type == 'm.room.member':
                # Allow removal/deactivation even while the Grid API is unreachable.
                allowed = (event.content.get('membership') not in ('join', 'invite') or
                           event.state_key in (marker['owner'], marker['agent_user_id']))
                return allowed, None
            if event.type == 'm.room.encryption':
                return (event.sender == marker['owner'] and
                        event.content.get('algorithm') == 'm.megolm.v1.aes-sha2'), None
            return event.sender == marker['owner'], None

        # Legacy Grid builds never add this envelope marker. Reject their
        # automatic contact/location/avatar broadcasts before storage/delivery.
        if (event.type != 'm.room.encrypted' or event.sender != marker['owner'] or
                event.content.get(MARKER) != marker['id']):
            return False, None
        try:
            result = await self.api.http_client.post_json_get_json(self.url, {
                'id': marker['id'], 'room_id': event.room_id, 'sender': event.sender,
            }, headers={'X-Grid-Agent-Policy': [self.token]})
            return result.get('allowed') is True, None
        except Exception:
            return False, None  # No cached grant or fallback during an outage.
