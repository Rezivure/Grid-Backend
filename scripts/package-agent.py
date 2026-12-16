#!/usr/bin/env python3
"""Package only the public connector, including its locked npm dependencies."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile

root = Path(__file__).resolve().parent.parent
agent = root / 'integrations' / 'agent'
version = json.loads((agent / 'package.json').read_text())['version']
output = Path(sys.argv[1] if len(sys.argv) > 1 else 'dist')
output.mkdir(parents=True, exist_ok=True)
archive = output / f'grid-agent-{version}.tgz'
files = sorted(agent.glob('*.js')) + [agent / name for name in (
    'package.json', 'package-lock.json', 'openclaw.plugin.json', 'README.md', 'MCP.md', 'AGENTS.md', 'assets/icon.png')]
# ClawHub accepts plain ustar entries only, so drop fractional timestamps too.
with tarfile.open(archive, 'w:gz', format=tarfile.USTAR_FORMAT) as bundle:
    for source in files + [root / 'LICENSE']:
        name = source.name if source.parent == root else source.relative_to(agent).as_posix()
        if not source.is_file() or source.is_symlink():
            raise ValueError(f'Expected a regular public source file: {source.name}')
        info = bundle.gettarinfo(str(source), arcname=f'package/{name}')
        info.mtime = int(info.mtime)
        info.uid = info.gid = 0
        info.uname = info.gname = ''
        info.mode = 0o755 if source.name == 'cli.js' else 0o644
        with source.open('rb') as content:
            bundle.addfile(info, content)
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
(output / 'SHA256SUMS').write_text(f'{digest}  {archive.name}\n')
print(archive)
