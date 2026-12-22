"""Owner presence, private-origin proof, passkey and revocable browser sessions."""

import hashlib
import json
import os
import secrets
import socket
import struct
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

ORIGIN = os.environ["TERM_ORIGIN"]
RP = urlsplit(ORIGIN).hostname
OWNER = os.environ["TERM_LOGIN"]
PARENT = os.environ.get("TERM_PARENT", "")
RUN = Path(os.environ["TERM_GRANTS"])
STATE = Path(os.environ["TERM_STATE"])
STATE.mkdir(exist_ok=True, parents=True, mode=0o700)
KEY = STATE / "passkey.json"
COOKIE = "__Host-terminal"
sessions, challenges, tickets = {}, {}, {}
UV = UserVerificationRequirement.REQUIRED


def revoked():
    try:
        return (RUN / "locked").stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def valid(session):
    return bool(
        session
        and session["expires"] > time.monotonic()
        and session["at"] > revoked()
        and sessions.get(session["cookie"]) is session
    )


def authenticated(req):
    session = sessions.get(req.cookies.get(COOKIE))
    if not valid(session) or not secrets.compare_digest(
        session["proof"].encode(), req.headers.get("X-Device", "").encode()
    ):
        raise web.HTTPUnauthorized()
    return session


def proxy(req):
    sock = req.transport.get_extra_info("socket")
    if not sock or sock.family != socket.AF_UNIX:
        return False
    # Only the root-owned Serve daemon can assert identity over the private UDS.
    _, uid, _ = struct.unpack(
        "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    )
    return uid == 0 and req.headers.getall("Tailscale-User-Login", []) == [OWNER]


@web.middleware
async def protect(request, handler):
    if (
        not proxy(request)
        or request.headers.get("X-Forwarded-Host", request.host)
        != urlsplit(ORIGIN).netloc
    ):
        raise web.HTTPForbidden()
    if request.method == "POST" or request.path == "/stream":
        if request.headers.get("Origin") != ORIGIN:
            raise web.HTTPForbidden()
    if request.method == "POST":
        if request.path != "/image" and request.content_type != "application/json":
            raise web.HTTPBadRequest()
        if request.path not in ("/options", "/verify"):
            request["session"] = authenticated(request)
    try:
        return await handler(request)
    except (ValueError, KeyError, TypeError):
        raise web.HTTPBadRequest() from None


async def headers(req, res):
    parent = PARENT if PARENT and req.path == "/inside" else "'none'"
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            **({"X-Frame-Options": "DENY"} if parent == "'none'" else {}),
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Cross-Origin-Resource-Policy": "same-origin"
            if parent == "'none'"
            else "cross-origin",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' blob:; connect-src 'self' "
            + ORIGIN.replace("https:", "wss:")
            + f"; frame-ancestors {parent}; form-action 'none'; manifest-src 'self'; base-uri 'none'",
        }
    )


def prune():
    for table in (challenges, tickets, sessions):
        for key, item in list(table.items()):
            if item["expires"] < time.monotonic() or item["at"] <= revoked():
                del table[key]


async def options(req):
    body = await req.json()
    prune()
    if len(challenges) >= 24:
        raise web.HTTPTooManyRequests()
    register = not KEY.exists()
    if register:
        grant = hashlib.sha256(body.get("launch", "").encode()).hexdigest()
        marker = RUN / grant
        try:
            issued = marker.stat().st_mtime_ns
        except FileNotFoundError:
            raise web.HTTPPreconditionRequired() from None
        if issued <= max(revoked(), time.time_ns() - 90_000_000_000):
            raise web.HTTPPreconditionRequired()
        obj = generate_registration_options(
            rp_id=RP,
            rp_name="BopBop Terminal",
            user_name="Terminal owner",
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED, user_verification=UV
            ),
        )
    else:
        key = json.loads(KEY.read_text())
        obj = generate_authentication_options(
            rp_id=RP,
            user_verification=UV,
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=bytes.fromhex(key["id"]))
            ],
        )
    ref = secrets.token_urlsafe()
    challenges[ref] = dict(
        embedded=bool(PARENT and body.get("embedded") is True),
        challenge=obj.challenge,
        register=register,
        expires=time.monotonic() + 90,
        at=time.time_ns(),
    )
    return web.json_response(
        dict(ref=ref, register=register, options=json.loads(options_to_json(obj)))
    )


async def verify(req):
    body = await req.json()
    prune()
    check = challenges.pop(body["ref"], None)
    if not check or check["register"] == KEY.exists():
        raise web.HTTPUnauthorized()
    params = dict(
        credential=body["credential"],
        expected_origin=ORIGIN,
        expected_rp_id=RP,
        expected_challenge=check["challenge"],
        require_user_verification=True,
    )
    try:
        if check["register"]:
            result = verify_registration_response(**params)
            key = dict(
                id=result.credential_id.hex(),
                public=result.credential_public_key.hex(),
                count=result.sign_count,
            )
        else:
            key = json.loads(KEY.read_text())
            result = verify_authentication_response(
                **params,
                credential_public_key=bytes.fromhex(key["public"]),
                credential_current_sign_count=key["count"],
            )
            if result.credential_id.hex() != key["id"]:
                raise ValueError
            key["count"] = result.new_sign_count
    except Exception:
        raise web.HTTPUnauthorized() from None
    tmp = KEY.with_suffix(".new")
    tmp.write_text(json.dumps(key))
    tmp.replace(KEY)
    cookie, proof = secrets.token_urlsafe(), secrets.token_urlsafe()
    sessions[cookie] = dict(
        cookie=cookie, proof=proof, at=time.time_ns(), expires=time.monotonic() + 43200
    )
    res = web.json_response(dict(proof=proof))
    res.set_cookie(
        COOKIE,
        cookie,
        max_age=43200,
        secure=True,
        httponly=True,
        partitioned=check["embedded"],
        samesite="None" if check["embedded"] else "Strict",
        path="/",
    )
    return res


async def lock(req):
    sessions.clear()
    tickets.clear()
    challenges.clear()
    res = web.json_response({})
    res.del_cookie(COOKIE, secure=True, httponly=True, samesite="Strict", path="/")
    return res
