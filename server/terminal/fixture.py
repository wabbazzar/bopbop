"""Disposable loopback TLS terminal with a separate tmux server and a virtual passkey."""

import asyncio
import hashlib
import os
import ssl
import subprocess
import tempfile
from pathlib import Path

from aiohttp import web


async def run(root):
    runner = None
    sock = str(root / "tmux")
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-keyout",
            str(root / "key"),
            "-out",
            str(root / "cert"),
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(root / "cert", root / "key")
    os.environ.update(
        TERM_ORIGIN="https://localhost",
        TERM_LOGIN="test",
        TERM_GRANTS=str(root),
        TERM_PROJECTS=str(root),
        TERM_SOCKET=sock,
        TERM_STATE=str(root / "state"),
    )
    (root / hashlib.sha256(b"ticket").hexdigest()).touch()
    from urllib.parse import urlsplit

    import access
    import app
    import mux

    access.proxy = lambda req: True
    runner = web.AppRunner(app.build(), access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=ctx)
    await site.start()
    access.ORIGIN = f"https://localhost:{runner.addresses[0][1]}"
    access.RP = urlsplit(access.ORIGIN).hostname
    try:
        await mux.tm("new", "-d", "-s", "atlas", "-c", str(root), "cat")
        await mux.tm("new", "-d", "-s", "workshop", "-c", str(root), "cat")
        p = await asyncio.create_subprocess_exec(
            "node", "test.mjs", access.ORIGIN, str(root)
        )
        result = await asyncio.wait_for(p.wait(), 120)
        if result:
            raise RuntimeError("browser checks failed")
    finally:
        await runner.cleanup()
        await mux.tm("kill-server")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
