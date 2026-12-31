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
    # Never connect disposable tests to installed delivery tools or private data.
    for key in (
        "BOPBOP_ARTIFACTS",
        "TERM_MEMOS_DB",
        "TERM_SIGNAL_ENV",
        "TERM_MEMOS_UPLOAD",
    ):
        os.environ.pop(key, None)
    os.environ.update(
        BOPBOP_BUTTON_USAGE="1", TERM_ORIGIN="https://localhost",
        TERM_LOGIN="test",
        TERM_GRANTS=str(root),
        TERM_PROJECTS=str(root),
        TERM_SOCKET=sock,
        TERM_STATE=str(root / "state"),
        TERM_SESSIONS=str(root),
    )
    (root / hashlib.sha256(b"ticket").hexdigest()).touch()
    from urllib.parse import urlsplit

    import access
    import app
    import mux
    import library
    import sqlite3
    from unittest.mock import patch

    # A session tmux has only just created can have no path or command yet.
    young = "\t".join(["1", "$0", "1", "@0", "%0", "1"] + [""] * (len(mux.FIELDS) - 6))
    assert len(mux.rows(await mux.execute(["printf", "%s\n", young]))) == 1

    # Local stand-ins exercise cursor initialization, owner scope and both
    # explicit delivery paths. No service credentials, sends or real files.
    src = root / "notes.db"
    dest = root / "imported"
    db = sqlite3.connect(src)
    db.executescript("""
        CREATE TABLE memo(id INTEGER, creator_id INTEGER, row_status TEXT);
        CREATE TABLE resource(id INTEGER, creator_id INTEGER, blob BLOB, filename TEXT, memo_id INTEGER);
        INSERT INTO memo VALUES(1,7,'NORMAL'),(2,8,'NORMAL');
        INSERT INTO resource VALUES(1,7,X'00','old.txt',1);
    """)
    library.sync_memos(dest, src, 7)
    db.executescript("""
        INSERT INTO resource VALUES(2,8,X'01','other.txt',2);
        INSERT INTO resource VALUES(3,7,X'02','personal.txt',1);
    """)
    db.close()
    library.sync_memos(dest, src, 7)
    library.sync_memos(dest, src, 7)
    (item,) = library.artifacts.manage(dest, {"action": "list"})["items"]
    assert item["name"] == "personal.txt"
    cfg = root / "fixture.env"
    cfg.write_text("SIGNAL_ACCOUNT=fixture-self\n")
    with patch.dict(
        os.environ, TERM_SIGNAL_ENV=str(cfg), TERM_MEMOS_UPLOAD="fixture-upload"
    ):
        with patch.object(library.urllib.request, "urlopen") as send:
            send.return_value.__enter__.return_value.read.return_value = (
                b'{"timestamp":"1"}'
            )
            library.share("Signal", "test.txt", b"example")
            import json

            payload = json.loads(send.call_args.args[0].data)
            assert (
                payload["recipients"] == ["fixture-self"]
                and payload["number"] == "fixture-self"
            )
        with patch.object(library.subprocess, "run") as send:
            library.share("Memos", "test.txt", b"example")
            assert send.call_args.args[0][-1] == "PRIVATE"
    print("Memos cursor, ownership and isolated delivery tests passed")

    access.proxy = lambda req: True
    runner = web.AppRunner(app.build(), access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=ctx)
    await site.start()
    access.ORIGIN = f"https://localhost:{runner.addresses[0][1]}"
    access.RP = urlsplit(access.ORIGIN).hostname

    async def shell(req):
        login = "other" if "other" in req.query else "owner"
        launch = access.digest(login) + "." + os.urandom(32).hex()
        (root / access.digest(launch)).touch()
        return web.Response(
            content_type="text/html",
            text=f"""<meta name="viewport" content="width=device-width,initial-scale=1">
        <script>
        onmessage=e=>{{
          if(e.origin!=="{access.ORIGIN}")return;
          if(e.data?.action==="chat-attachment")window.chosen=e.data.file.name;
          if(e.data==="close-terminal")window.returned=true;
          if(e.data!=="terminal-ready")return;
          const channel=new MessageChannel();
          channel.port1.onmessage=event=>event.ports[0].postMessage({{result:{{items:[{{
            id:'abc',name:'public.txt',title:'public.txt',size:10,stamp:1,saved:0,batch:'',
            uses:[{{project:'',source:'Chat 1'}}]}}]}}}});
          e.source.postMessage('watch-activity',e.origin);
          e.source.postMessage('chat-files',e.origin,[channel.port2]);
        }}
        </script>
        <iframe style="position:fixed;inset:0;width:100%;height:100%;border:0" src="{access.ORIGIN}/inside#{launch}"
        allow="publickey-credentials-get; publickey-credentials-create"></iframe>""",
        )

    async def restart_sessions(req):
        # Simulate the service losing all process state while the browser
        # keeps its original cookie and proof. Check both hard deadlines.
        assert access.SESSION_FILE.is_file()
        (original,) = access.sessions.values()
        before = original.copy()
        access.sessions.clear()
        access.challenges.clear()
        access.tickets.clear()
        access.restore_sessions()
        (restored,) = access.sessions.values()
        assert restored == before and access.valid(restored)
        assert access.SESSION_TTL == 43200
        with patch.object(access.time, "time_ns", return_value=before["at"] + 43200 * 10**9):
            assert not access.valid(restored)
        with patch.object(access.time, "monotonic", return_value=before["expires"]):
            assert not access.valid(restored)
        return web.json_response({"ok": True})

    parent = web.Application()
    async def household_auth(req):
        access.sessions.clear()
        access.restore_sessions()
        assert not access.sessions and not access.SESSION_FILE.exists()
        access.HOUSEHOLD = True
        access.KEY.unlink()
        return web.json_response({"ok": True})

    parent.router.add_post("/household-auth", household_auth)
    parent.router.add_post("/restart-sessions", restart_sessions)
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
up = down = 0
while True:
    chunk=os.read(0,4096)
    up += chunk.count(b'[<64;')
    down += chunk.count(b'[<65;')
    # Show just the latest direction so a previous wheel can't pass a swipe check.
    os.write(1, f'\\x1b[2J\\x1b[Hup={up} down={down}'.encode())
    if b'[<64;' in chunk: os.write(1,b'\\r\\nearlier-message')
    if b'[<65;' in chunk: os.write(1,b'\\r\\nnewest-message')
    if b'finish' in chunk: break
""")
        await mux.tm("new", "-d", "-s", "atlas", "-c", str(root), "cat")
        # Launch the real CLI with isolated configuration and no installed packs.
        (root / "sample").mkdir()
        await mux.tm("set-environment", "-g", "HOME", str(root))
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
        access.sessions.clear()
        access.restore_sessions()
        assert not access.sessions and not access.SESSION_FILE.exists()
        print("Sign-out revocation survived session reload")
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
