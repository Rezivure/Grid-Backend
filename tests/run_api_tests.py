"""Run inside an ephemeral container on the isolated test network."""
import json
import os
from pathlib import Path
import pytest

config = json.loads(Path('/config/api.json').read_text())
assert config['server_name'].endswith('.test'), 'Refusing a non-test database'
os.environ['GRID_AGENT_TEST_DATABASE_URL'] = config['database_url']
raise SystemExit(pytest.main(['/work/tests', '-q', '-p', 'no:cacheprovider']))
