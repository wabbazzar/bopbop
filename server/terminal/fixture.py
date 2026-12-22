"""Disposable loopback TLS terminal with a separate tmux server and a virtual passkey."""

import asyncio
import fcntl
import hashlib
import os
import ssl
import struct
import subprocess
import tempfile
import termios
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

    async def shell(req):
        return web.Response(
            content_type="text/html",
            text=f"""<meta name="viewport" content="width=device-width,initial-scale=1">
        <iframe style="position:fixed;inset:0;width:100%;height:100%;border:0" src="{access.ORIGIN}/inside#ticket"
        allow="publickey-credentials-get; publickey-credentials-create"></iframe>""",
        )

    parent = web.Application()
    parent.router.add_get("/app", shell)
    host = web.AppRunner(parent, access_log=None)
    await host.setup()
    await web.TCPSite(host, "127.0.0.1", 0, ssl_context=ctx).start()
    access.PARENT = f"https://127.0.0.1:{host.addresses[0][1]}"
    master, slave = os.openpty()
    desktop = None
    try:
        # A synthetic mouse-aware, alternate-screen client like an agent UI.
        (root / "wheel.py").write_text("""import os,tty
tty.setraw(0)
os.write(1,b'\\x1b[?1049h\\x1b[?1000h\\x1b[?1006hagent-ready')
while True:
    chunk=os.read(0,4096)
    if b'[<64;' in chunk: os.write(1,b'\\r\\nearlier-message')
    if b'[<65;' in chunk: os.write(1,b'\\r\\nnewest-message')
    if b'finish' in chunk: break
""")
        await mux.tm("new", "-d", "-s", "atlas", "-c", str(root), "cat")
        await mux.tm("set-option", "-g", "mouse", "on")
        await mux.tm("new", "-d", "-s", "workshop", "-c", str(root), "cat")
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 80, 212, 0, 0))
        desktop = await asyncio.create_subprocess_exec(
            *mux.TMUX,
            "attach-session",
            "-E",
            "-t",
            "workshop",
            env=mux.CLEAN,
            start_new_session=True,
            stdin=slave,
            stdout=slave,
            stderr=slave,
        )
        p = await asyncio.create_subprocess_exec(
            "node", "test.mjs", access.ORIGIN, str(root), access.PARENT
        )
        result = await asyncio.wait_for(p.wait(), 120)
        if result:
            raise RuntimeError("browser checks failed")
    finally:
        await host.cleanup()
        await runner.cleanup()
        os.close(slave)
        os.close(master)
        await mux.tm("kill-server")
        if desktop:
            await desktop.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
