#!/usr/bin/env python3
"""Install/remove the self-contained native Vim completion package for this user."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    'plugin/bopbop.vim': ROOT/'templates/vim/plugin/bopbop.vim',
    'completion/bopbop_completion.vim': ROOT/'bin/bopbop_completion.vim',
    'completion/bopbop_completion.py': ROOT/'bin/bopbop_completion.py',
}
MANIFEST = '.bopbop-package.json'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(destination, remove=False):
    manifest = destination/MANIFEST
    old = json.loads(manifest.read_text()) if manifest.exists() else {}
    # Preserve local edits and never overwrite/remove unowned files.
    for name in FILES:
        target = destination/name
        if target.exists() and (name not in old or digest(target) != old[name]):
            raise SystemExit(f'Preserving unowned or modified file: {target}')
    if remove:
        for name in FILES:
            target = destination/name
            if name in old and target.exists():
                target.unlink()
        if manifest.exists():
            manifest.unlink()
        for directory in [destination/'plugin', destination/'completion', destination]:
            if directory.exists() and not any(directory.iterdir()):
                directory.rmdir()
        return
    hashes = {}
    for name, source in FILES.items():
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name+'.new')
        if temporary.exists():
            raise SystemExit(f'Preserving existing temporary file: {temporary}')
        temporary.write_bytes(source.read_bytes())
        temporary.replace(target)
        hashes[name] = digest(target)
    manifest.write_text(json.dumps(hashes, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path,
        default=Path.home()/'.vim/pack/bopbop/start/bopbop-completion')
    parser.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    install(args.destination.expanduser(), args.uninstall)
    print(('Removed: ' if args.uninstall else 'Installed: ')+str(args.destination))
