"""Typed discovery-only adapter to the installed protected media wrapper."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def command(tool, arguments):
    if tool == 'movie_library' and arguments == {}:
        return ['movie', '--list']
    if tool == 'movie_download_status' and arguments == {}:
        return ['movie', '--status']
    if tool == 'movie_search' and {'title', 'limit'} <= set(arguments) <= {'title', 'year', 'limit'}:
        title, year, limit = arguments['title'], arguments.get('year'), arguments['limit']
        if (not isinstance(title, str) or not title.strip() or title.startswith('-')
                or len(title) > 200 or any(ord(c) < 32 for c in title)
                or ('year' in arguments and (type(year) is not int or not 1888 <= year <= 2100))
                or type(limit) is not int or not 1 <= limit <= 5):
            raise ValueError('Invalid search arguments')
        return ['movie', title, *(['--year', str(year)] if year is not None else []),
                '--candidates', str(limit), '--dry-run']
    raise ValueError('Unsupported discovery operation or arguments')


def main():
    try:
        request = json.loads(sys.stdin.buffer.read(8193))
        argv = command(request['tool'], request['arguments'])
        root = os.environ.get('BOPBOP_MEDIA_WORKSPACE')
        if not root:
            raise ValueError('Set BOPBOP_MEDIA_WORKSPACE to the installed protected media workspace')
        root = Path(root).expanduser().resolve()
        wrapper = root / 'scripts/media-fetch'
        if not wrapper.is_file():
            raise ValueError('Protected scripts/media-fetch wrapper is missing')
        # Inherit the pack handler process group so cancellation reaps descendants.
        with tempfile.TemporaryFile() as output:
            proc = subprocess.run([str(wrapper), *argv], cwd=root, stdout=output,
                                  stderr=subprocess.STDOUT, timeout=50)
            size = output.tell()
            output.seek(0)
            text = output.read(12000).decode('utf-8', errors='replace')
        text = re.sub(r'magnet:\?\S+', '[redacted magnet]', text, flags=re.I)
        text = re.sub(r'\b[0-9a-fA-F]{40}\b', '[redacted hash]', text)
        result = {'ok': proc.returncode == 0, 'source': 'scripts/media-fetch',
                  'exit_code': proc.returncode, 'truncated': size > 12000,
                  'output_bytes': size, 'output': text}
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        result = {'ok': False, 'state': 'unavailable', 'error': str(exc)[:240]}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
