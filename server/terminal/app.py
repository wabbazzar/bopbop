"""Private interactive terminal. Access is gated before a tmux client exists."""

import asyncio
import contextlib
import io
import os
import secrets
import sqlite3
import time
from pathlib import Path

from aiohttp import WSMsgType, web
from PIL import Image, ImageOps

import access
import mux
import library

ROOT = Path(__file__).parent
IMAGES = access.STATE / "images"
IMAGES.mkdir(mode=0o700, exist_ok=True)
Image.MAX_IMAGE_PIXELS = 16_000_000
writers = {}
upload_lock = asyncio.Lock()


async def page(req):
    if req.path in ("/bopbop.svg", "/bopbop-busy.svg"):
        return web.FileResponse(ROOT.parents[1] / "static" / req.path[1:])
    paths = {
        "/": "ui/index.html",
        "/inside": "ui/index.html",
        "/app.js": "build/main.js",
        "/pdf.min.mjs": "build/pdf.min.mjs",
        "/pdf.worker.min.mjs": "build/pdf.worker.min.mjs",
        "/app.css": "build/main.css",
        "/mark.svg": "ui/mark.svg",
        "/manifest.webmanifest": "ui/manifest.webmanifest",
    }
    return web.FileResponse(ROOT / paths[req.path])


async def ticket(req):
    access.prune()
    if len(access.tickets) > 32:
        raise web.HTTPTooManyRequests()
    body = await req.json()
    ref = body["id"]
    d = await mux.target(ref)
    if ref in writers and writers[ref][1] != body["view"] and not body.get("takeover"):
        raise web.HTTPConflict()
    token = secrets.token_urlsafe()
    access.tickets[token] = dict(
        ref=ref,
        session=req["session"],
        view=body["view"],
        takeover=body.get("takeover"),
        at=time.time_ns(),
        expires=time.monotonic() + 12,
    )
    return web.json_response(
        dict(ticket=token, cols=int(d["window_width"]), rows=int(d["window_height"]))
    )


def expire():
    for path in IMAGES.glob("*.png"):
        if path.stat().st_mtime < time.time() - 86400:
            path.unlink(missing_ok=True)


def store_image(raw):
    expire()
    if sum(p.stat().st_size for p in IMAGES.glob("*.png")) > 240 * 1024 * 1024:
        raise web.HTTPInsufficientStorage()
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as img:
            if img.width * img.height > 16_000_000:
                raise ValueError
            img.thumbnail((2048, 2048))
            safe = ImageOps.exif_transpose(img).convert("RGB")
            safe.info.clear()
    except Exception:
        raise web.HTTPBadRequest() from None
    path = IMAGES / (secrets.token_hex(16) + ".png")
    with path.open("xb") as f:
        safe.save(f, format="PNG")
    return str(path)


async def image(req):
    if upload_lock.locked():
        raise web.HTTPTooManyRequests()
    async with upload_lock:
        raw = await req.read()
        path = await asyncio.to_thread(store_image, raw)
        if target := req.headers.get("X-Pane"):
            pane = await mux.target(target)
            await asyncio.to_thread(
                library.artifacts.put, library.ROOT, Path(path).read_bytes(), "Image.png",
                "Terminal · " + pane["pane_current_command"],
                library.artifacts.project(pane["pane_current_path"]), private=True,
            )
        return web.json_response(dict(path=path))


async def stream(req):
    ws = web.WebSocketResponse(max_msg_size=65536, compress=False, heartbeat=15)
    await ws.prepare(req)
    ref = None
    tasks = []
    client = None
    try:
        first = await ws.receive_json(timeout=6)
        token = access.tickets.pop(first["ticket"], None)
        if not token or token["expires"] < time.monotonic():
            # A stale one-use ticket needs a new handshake, not a passkey.
            await ws.close(code=4002)
            return ws
        if (
            not access.valid(token["session"])
            or access.digest(req.cookies.get(access.COOKIE, "")) != token["session"]["cookie"]
        ):
            await ws.close(code=4001)
            return ws
        ref = token["ref"]
        d = await mux.target(ref)
        previous = writers.get(ref)
        if previous and previous[1] != token["view"] and not token["takeover"]:
            await ws.close(code=4003)
            return ws
        writers[ref] = (ws, token["view"])
        if previous:
            await previous[0].close(code=4003)
        client = mux.Client(ref)
        await client.open(d, first["cols"], first["rows"])

        def current():
            return writers.get(ref, (None,))[0] is ws and access.valid(token["session"])

        async def output():
            ready = False
            while current():
                buf = await client.read()
                if not buf or not current():
                    return
                if not ready:
                    await mux.target(ref, True)
                    await ws.send_json({"ready": True})
                    ready = True
                await asyncio.wait_for(ws.send_bytes(buf), 4)

        async def inputs():
            pasted = 0
            async for msg in ws:
                if not current():
                    return
                if msg.type == WSMsgType.BINARY:
                    # Keep Return separate from the paste burst for agent TUIs.
                    if msg.data == b"\r" and pasted:
                        await asyncio.sleep(max(0, pasted + 0.18 - time.monotonic()))
                    d = await mux.target(ref, True)
                    if d["pane_mode"] == "copy-mode":
                        await client.scroll(d, 0)
                        d = await mux.target(ref, True)
                        if d["pane_mode"]:
                            raise web.HTTPGone()
                    if current():
                        await client.write(msg.data)
                        pasted = time.monotonic() if len(msg.data) > 1 else 0
                        await ws.send_json({"ack": True})
                elif msg.type == WSMsgType.TEXT:
                    data = msg.json()
                    if data.get("ping"):
                        await ws.send_json({"pong": True})
                    elif type(data.get("wheel")) is int:
                        d = await mux.target(ref, True)
                        if current():
                            await client.scroll(d, data["wheel"])
                    elif "cols" in data:
                        client.resize(data["cols"], data["rows"])

        async def monitor():
            dims = None
            while current():
                await asyncio.sleep(1)
                d = await mux.target(ref, True)
                value = (
                    int(d["window_width"]),
                    int(d["window_height"]),
                    int(d["session_attached"]),
                    d["pane_mode"] == "copy-mode",
                )
                if value != dims:
                    dims = value
                    await ws.send_json(
                        dict(
                            cols=dims[0], rows=dims[1], clients=dims[2], copying=dims[3]
                        )
                    )
            await ws.close(code=4001)

        tasks = [asyncio.create_task(fn()) for fn in (output, inputs, monitor)]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except web.HTTPGone:
        await ws.close(code=4004)
    except (TimeoutError, KeyError, ValueError, TypeError, ConnectionError, OSError):
        pass
    finally:
        if ref and writers.get(ref, (None,))[0] is ws:
            writers.pop(ref)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if client:
            await client.close()
        await ws.close()
    return ws


async def housekeeping(app):
    async def clean():
        while True:
            access.prune()
            expire()
            try:
                await asyncio.to_thread(library.review_buttons)
            except (OSError, ValueError, sqlite3.Error):
                app.logger.warning("Private button review failed")
            try:
                await asyncio.to_thread(library.sweep)
            except (OSError, ValueError, sqlite3.Error):
                app.logger.warning("Private artifact cleanup or import failed")
            await asyncio.sleep(60)

    task = asyncio.create_task(clean())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def stop(app):
    await asyncio.gather(*(ws.close(code=1012) for ws, _ in list(writers.values())))


def build():
    access.restore_sessions()
    app = web.Application(middlewares=[access.protect], client_max_size=6 * 1024**2)
    app.on_response_prepare.append(access.headers)
    app.cleanup_ctx.append(housekeeping)
    app.on_shutdown.append(stop)
    for path in [
        "/",
        "/inside",
        "/app.js",
        "/pdf.min.mjs", "/pdf.worker.min.mjs",
        "/app.css",
        "/mark.svg",
        "/bopbop.svg",
        "/bopbop-busy.svg",
        "/manifest.webmanifest",
    ]:
        app.router.add_get(path, page)
    app.router.add_get("/stream", stream)
    app.router.add_get("/report-frame", library.viewer)
    app.router.add_post("/usage", library.button_usage)
    app.router.add_post("/artifacts", library.handle)
    app.router.add_post("/artifacts/upload", library.handle)
    for path, handler in dict(
        entry=access.entry,
        options=access.options,
        resume=access.resume,
        verify=access.verify,
        lock=access.lock,
        roster=mux.roster,
        create=mux.create,
        manage=mux.manage,
        ticket=ticket,
        image=image,
    ).items():
        app.router.add_post("/" + path, handler)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    web.run_app(
        build(),
        path=os.environ["TERM_LISTEN"],
        access_log=None,
        print=None,
        shutdown_timeout=4,
    )
