#!/usr/bin/env python3
"""Create local configuration, or toggle agents without removing room protection."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets

ROOT = Path(__file__).resolve().parents[1]


def private_write(path, content):
    with path.open('x', encoding='utf-8') as handle:
        os.chmod(path, 0o600)
        handle.write(content)


def configure(server_name, public_host, agents, root=ROOT):
    # Keep hostnames out of proxy syntax and generated URLs.
    pattern = r'(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?'
    if not all(re.fullmatch(pattern, name or '') and '..' not in name
               for name in (server_name, public_host)):
        raise ValueError('Use DNS hostnames without schemes, ports, or paths.')
    runtime = root / 'runtime'
    if runtime.exists() or (root / '.env').exists():
        raise ValueError('Configuration already exists; use --agents on/off or edit it explicitly.')
    runtime.mkdir(mode=0o700)
    pg = secrets.token_hex(32)
    api_password = secrets.token_hex(32)
    synapse_password = secrets.token_hex(32)
    registration = secrets.token_hex(32)
    policy = secrets.token_hex(32)
    config = {
        'server_name': server_name, 'public_url': f'https://{public_host}',
        'synapse_url': 'http://synapse:8008',
        'database_url': f'postgresql://grid_api:{api_password}@postgres:5432/grid_api',
        'admin_token_file': '/config/admin-token',
        'session_secret': secrets.token_hex(32), 'policy_secret': policy,
        'agents_enabled': agents,
    }
    private_write(runtime / 'api.json', json.dumps(config, indent=2) + '\n')
    private_write(runtime / 'bootstrap.json', json.dumps({
        'registration_secret': registration, 'username': 'grid_service_' + secrets.token_hex(6),
    }, indent=2) + '\n')
    private_write(runtime / 'postgres.env', f'POSTGRES_PASSWORD={pg}\nPOSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=C\n')
    private_write(runtime / 'init.sql',
                  f"CREATE USER synapse WITH PASSWORD '{synapse_password}';\n"
                  "CREATE DATABASE synapse OWNER synapse ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C' TEMPLATE template0;\n"
                  f"CREATE USER grid_api WITH PASSWORD '{api_password}';\n"
                  "CREATE DATABASE grid_api OWNER grid_api;\n")
    # PostgreSQL drops root before reading this bind mount. The parent remains
    # 0700, so other host users still cannot access the generated passwords.
    (runtime / 'init.sql').chmod(0o644)
    homeserver = {
        'server_name': server_name, 'public_baseurl': f'https://{public_host}/',
        # Existing Grid clients set creator power levels explicitly.
        'default_room_version': '11',
        'report_stats': False, 'enable_registration': False,
        'registration_shared_secret': registration,
        'macaroon_secret_key': secrets.token_hex(32), 'form_secret': secrets.token_hex(32),
        'signing_key_path': '/data/server.signing.key', 'media_store_path': '/data/media',
        'listeners': [{'port': 8008, 'tls': False, 'type': 'http', 'x_forwarded': True,
                       'bind_addresses': ['0.0.0.0'],
                       'resources': [{'names': ['client', 'federation'], 'compress': False}]}],
        'database': {'name': 'psycopg2', 'args': {
            'user': 'synapse', 'password': synapse_password, 'database': 'synapse',
            'host': 'postgres', 'port': 5432, 'cp_min': 5, 'cp_max': 10}},
        'modules': [{'module': 'grid_synapse.agent_policy.AgentRoomPolicy', 'config': {
            'policy_url': 'http://grid-api:8000', 'shared_secret': policy}}],
        'log_config': '/data/log.config',
    }
    # JSON is also valid YAML and avoids interpolating passwords into YAML text.
    private_write(runtime / 'homeserver.yaml', json.dumps(homeserver, indent=2) + '\n')
    private_write(runtime / 'log.config', json.dumps({
        'version': 1, 'handlers': {'console': {'class': 'logging.StreamHandler'}},
        'root': {'level': 'WARNING', 'handlers': ['console']},
        'disable_existing_loggers': False,
    }, indent=2) + '\n')
    private_write(root / '.env', f'GRID_PUBLIC_HOST={public_host}\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server-name')
    parser.add_argument('--public-host')
    parser.add_argument('--agents', choices=['on', 'off'], default='off')
    args = parser.parse_args()
    if args.server_name:
        configure(args.server_name, args.public_host or args.server_name, args.agents == 'on')
        print('Created private runtime configuration. Follow the README bootstrap steps.')
    else:
        path = ROOT / 'runtime/api.json'
        config = json.loads(path.read_text())
        config['agents_enabled'] = args.agents == 'on'
        temporary = path.with_suffix('.tmp')
        private_write(temporary, json.dumps(config, indent=2) + '\n')
        temporary.replace(path)
        print('Updated agents toggle. Restart grid-api to apply; keep the Synapse policy loaded.')


if __name__ == '__main__':
    main()
