"""Dedicated OAuth client. Only this worker sees Google credentials and refresh tokens."""

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask, request

if __package__:
    from .mail_filters import valid_filter
else:
    from mail_filters import valid_filter

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 16384
ZONE = ZoneInfo("America/Chicago")
SCOPES = "openid email https://www.googleapis.com/auth/gmail.metadata https://www.googleapis.com/auth/calendar.events.owned.readonly"
WRITE = "https://www.googleapis.com/auth/calendar.events.owned"
FILTER_SCOPES = "https://www.googleapis.com/auth/gmail.settings.basic https://www.googleapis.com/auth/gmail.labels"
pending = {}
cache = {}
guard = threading.RLock()
locks = {}
REDIRECT = os.environ.get("ORIGIN", "") + "/"
STATE = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/bop-google"))
CREDS = Path(
    os.environ.get("CREDENTIALS_DIRECTORY", "/run/credentials/bop-google.service")
)


def client():
    return json.loads((CREDS / "google.json").read_text())["web"]


def vault():
    return Fernet((CREDS / "key").read_bytes().strip())


def token(**kwargs):
    cfg = client()
    result = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            **kwargs,
        },
        timeout=7,
        trust_env=False,
    )
    result.raise_for_status()
    return result.json()


def get(url, access, params=None):
    r = httpx.get(
        url,
        headers={"Authorization": "Bearer " + access},
        params=params,
        timeout=7,
        trust_env=False,
    )
    r.raise_for_status()
    return r.json()


def read_google(access):
    now = datetime.now(ZONE)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight - timedelta(days=now.weekday())
    data = {}
    try:
        data["mail"] = int(
            get(
                "https://gmail.googleapis.com/gmail/v1/users/me/labels/INBOX",
                access,
                {"fields": "messagesUnread"},
            ).get("messagesUnread", 0)
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        data["issue"] = "Gmail needs attention."
    try:
        events = []
        # Fetch this week first so a crowded history never displaces today's records.
        for a, b in [
            (start, midnight + timedelta(days=8)),
            (start - timedelta(days=90), start),
        ]:
            res = get(
                "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                access,
                {
                    "timeMin": a.isoformat(),
                    "timeMax": b.isoformat(),
                    "orderBy": "startTime",
                    "singleEvents": "true",
                    "maxResults": 500,
                    "fields": "nextPageToken,items(id,summary,start,end,status,attendees(self,responseStatus))",
                },
            )
            if res.get("nextPageToken") and a == start:
                data["partial"] = True
            for e in res.get("items", []):
                if e.get("status") == "cancelled" or any(
                    x.get("self") and x.get("responseStatus") == "declined"
                    for x in e.get("attendees", [])
                ):
                    continue
                title = " ".join(e.get("summary", "Busy").split())[:100]
                if a != start and not re.search(
                    r"\b(date night|date with|night out|dinner date|anniversary dinner)\b",
                    title,
                    re.IGNORECASE,
                ):
                    continue
                times = [e[k].get("dateTime") or e[k]["date"] for k in ["start", "end"]]
                if (
                    a != start
                    and datetime.fromisoformat(times[1]).astimezone(ZONE) > start
                ):
                    continue
                event = {"name": title, "start": times[0], "end": times[1]}
                if a == start and e.get("id"):
                    event["identity"] = hashlib.sha256(e["id"].encode()).hexdigest()
                events.append(event)
            data["calendar"] = events
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        data["issue"] = (
            "Check Calendar access."
            if "calendar" not in data
            else "Past date suggestions unavailable."
        )
    return data


def binding(record):
    return hashlib.sha256(record["sub"].encode()).hexdigest()


def requested_scopes(writable, filters):
    scopes = SCOPES.replace(WRITE + ".readonly", WRITE) if writable else SCOPES
    return scopes + " " + FILTER_SCOPES if filters else scopes


def create_event(name, record, draft):
    # A server-stored, user-approved proposal. Never forward arbitrary event fields.
    if not record.get("writable") or draft.get("binding")!=binding(record):
        return {"error":"Enable calendar creation for the same Google account in Settings."}
    start=datetime.fromisoformat(draft["start"])
    minutes=draft["minutes"]
    if not re.fullmatch("[a-f0-9]{32}",draft["id"]) or not start.tzinfo or not 1<=minutes<=1440:
        return {"error":"Invalid event draft."}
    if start<=datetime.now(ZONE):
        return {"error":"The start time has passed. Ask for a new draft."}
    end=datetime.fromtimestamp(start.timestamp()+minutes*60, ZONE)
    event={"id":draft["id"],"summary":draft["title"],
           "start":{"dateTime":start.isoformat()},"end":{"dateTime":end.isoformat()}}
    access=token(grant_type="refresh_token", refresh_token=record["refresh"])["access_token"]
    url="https://www.googleapis.com/calendar/v3/calendars/primary/events"
    response=httpx.post(url,headers={"Authorization":"Bearer "+access},
                        json=event,params={"sendUpdates":"none","fields":"id,status,summary,start,end"},
                        trust_env=False,timeout=10)
    if response.status_code==409:
        # A lost response is safe to retry with exactly the same event id.
        result=get(url+"/"+event["id"],access,{"fields":"id,status,summary,start,end"})
    else:
        response.raise_for_status()
        result=response.json()
    if (result.get("id")!=event["id"] or result.get("status")!="confirmed"
        or result.get("summary")!=event["summary"]
        or any(datetime.fromisoformat(result[k]["dateTime"])!=datetime.fromisoformat(event[k]["dateTime"])
               for k in ("start","end"))):
        return {"error":"Could not verify this event. Check Calendar."}
    cache.pop(name,None)
    return {"created":True}


def create_filter(record, draft):
    """Run only under the member lock, including the duplicate check."""
    if (
        not isinstance(draft, dict)
        or set(draft) != {"kind", "id", "binding", "sender", "subject", "label", "archive"}
        or draft["kind"] != "filter"
        or not isinstance(draft["id"], str)
        or not re.fullmatch("[a-f0-9]{32}", draft["id"])
        or not valid_filter(draft)
    ):
        return {"error": "Invalid filter draft."}
    denied = {"error": "Enable Gmail filters for the same Google account in Settings."}
    if record.get("filters") is not True or draft["binding"] != binding(record):
        return denied
    creds = token(grant_type="refresh_token", refresh_token=record["refresh"])
    if "scope" in creds and not set(FILTER_SCOPES.split()) <= set(creds["scope"].split()):
        return denied

    def check(response):
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid Gmail response")
        return data

    def user_label(label):
        return (
            label.get("type") == "user"
            and label.get("name") == draft["label"]
            and isinstance(label.get("id"), str)
            and bool(label["id"])
        )

    with httpx.Client(
        base_url="https://gmail.googleapis.com/gmail/v1/users/me/",
        headers={"Authorization": "Bearer " + creds["access_token"]},
        trust_env=False,
        timeout=5,
    ) as gmail:
        labels = check(gmail.get("labels", params={"fields": "labels(id,name,type)"}))["labels"]
        if not isinstance(labels, list):
            raise ValueError("Invalid label list")
        matches = [
            item for item in labels if item["name"].casefold() == draft["label"].casefold()
        ]
        if matches:
            if len(matches) != 1 or not user_label(matches[0]):
                return {"error": "Choose a distinct Gmail user label or match its exact spelling."}
            label = matches[0]
        else:
            label = check(gmail.post("labels", json={"name": draft["label"]}))
            if not user_label(label):
                return {"error": "Label creation unconfirmed. Check Gmail labels before retrying."}

        criteria = {}
        if draft["sender"]:
            criteria["from"] = draft["sender"]
        if draft["subject"]:
            criteria["subject"] = draft["subject"]
        action = {"addLabelIds": [label["id"]]}
        if draft["archive"]:
            action["removeLabelIds"] = ["INBOX"]

        def same_filter(rule):
            if not isinstance(rule.get("id"), str) or not rule["id"]:
                raise ValueError("Missing Gmail filter identity")
            return rule["criteria"] == criteria and rule["action"] == action

        path = "settings/filters"
        listing = check(gmail.get(path))
        existing = listing["filter"] if listing else []
        if not isinstance(existing, list):
            raise ValueError("Invalid filter list")
        if not any(same_filter(rule) for rule in existing):
            result = check(gmail.post(path, json={"criteria": criteria, "action": action}))
            if not same_filter(result):
                return {"error": "Filter creation unconfirmed. Check Gmail filters before retrying."}
    return {"created": True}


def operate(name, session, op, body):
    file = STATE / (name + ".token")
    if op == "disconnect":
        with guard:
            cache.pop(name, None)
            pending.pop(name, None)
            file.unlink(missing_ok=True)
        return {"ok": True}
    if not (CREDS / "google.json").is_file() or "web" not in json.loads(
        (CREDS / "google.json").read_text()
    ):
        return {"ready": False, "issue": "Google setup is pending."}
    if op in ("start", "enable", "enable_filters"):
        prior = {}
        if op != "start":
            if not file.is_file():
                return {"error": "Connect Google before enabling changes."}
            prior = json.loads(vault().decrypt(file.read_bytes()))
        writable = op == "enable" or prior.get("writable") is True
        filters = op == "enable_filters" or prior.get("filters") is True
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(60)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        with guard:
            pending[name] = (session, state, verifier, time.time() + 600, writable, filters)
        return {
            "url": "https://accounts.google.com/o/oauth2/v2/auth?"
            + urlencode(
                {
                    "client_id": client()["client_id"],
                    "redirect_uri": REDIRECT,
                    "response_type": "code",
                    "scope": requested_scopes(writable, filters),
                    "access_type": "offline",
                    "prompt": "consent select_account",
                    "code_challenge_method": "S256",
                    "code_challenge": challenge,
                    "state": state,
                }
            )
        }
    if op == "finish":
        with guard:
            check = pending.get(name)
            if (
                not check
                or check[0] != session
                or check[3] < time.time()
                or not secrets.compare_digest(check[1], body.get("state", ""))
            ):
                return {"error": "This connection expired. Start again from Settings."}
            del pending[name]
        creds = token(
            grant_type="authorization_code",
            code=body["code"],
            redirect_uri=REDIRECT,
            code_verifier=check[2],
        )
        writable, filters = check[4:]
        upgrade = writable or filters
        requested = requested_scopes(writable, filters)
        if not set(requested.split()[2:]).issubset(
            creds.get("scope", "").split()
        ) or not creds.get("refresh_token"):
            return {
                "error": "Allow all requested Gmail and Calendar permissions to finish linking."
            }
        who = get(
            "https://openidconnect.googleapis.com/v1/userinfo", creds["access_token"]
        )
        if who.get("email_verified") is not True:
            return {"error": "Choose a verified Google account."}
        if upgrade and (
            not file.is_file()
            or json.loads(vault().decrypt(file.read_bytes()))["sub"] != who["sub"]
        ):
            return {"error": "Choose the same Google account to enable changes."}
        with guard:
            for other in STATE.glob("*.token"):
                if (
                    other != file
                    and json.loads(vault().decrypt(other.read_bytes()))["sub"]
                    == who["sub"]
                ):
                    return {"error": "Choose a different Google account."}
            record = {
                "writable": writable,
                "filters": filters,
                "refresh": creds["refresh_token"],
                "account": who["email"],
                "sub": who["sub"],
            }
            tmp = file.with_suffix(".tmp")
            tmp.write_bytes(vault().encrypt(json.dumps(record).encode()))
            tmp.replace(file)
            cache.pop(name, None)
        return {"ok": True, "upgrade": upgrade}
    if op == "create_filter":
        if not file.is_file():
            return {"error": "Connect Google in Settings."}
        try:
            return create_filter(json.loads(vault().decrypt(file.read_bytes())), body.get("draft"))
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            return {"error": "Filter creation unconfirmed. Check Gmail filters and labels before retrying."}
    if op=="create":
        if not file.is_file():
            return {"error":"Connect Google in Settings."}
        try:
            return create_event(name,json.loads(vault().decrypt(file.read_bytes())),body["draft"])
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            return {"error":"Creation unconfirmed. Check your Google Calendar before retrying."}
    if op != "status":
        return {"error": "Unknown operation."}
    if not file.is_file():
        return {"ready": True, "linked": False, "filters": False}
    stamp, data = cache.get(name, (0, {}))
    if (
        time.time() - stamp < 300
        and datetime.fromtimestamp(stamp, ZONE).date() == datetime.now(ZONE).date()
    ):
        return data
    record = json.loads(vault().decrypt(file.read_bytes()))
    data = {
        "ready": True,
        "linked": True,
        "account": record["account"],
        "writable": record.get("writable", False),
        "filters": record.get("filters") is True,
        "binding": binding(record),
    }
    try:
        creds = token(grant_type="refresh_token", refresh_token=record["refresh"])
        data.update(read_google(creds["access_token"]))
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        data["issue"] = "Refresh failed. Reconnect Google."
    cache[name] = (time.time(), data)
    return data


@app.post("/google")
def google():
    data = request.get_json()
    name = data["name"]
    if not re.fullmatch("[a-z]{1,32}", name):
        return {"error": "Unknown account."}, 400
    with guard:
        lock = locks.setdefault(name, threading.Lock())
    with lock:
        try:
            return operate(name, data["session"], data["action"], data)
        except (
            httpx.HTTPError,
            KeyError,
            ValueError,
            OSError,
            InvalidToken,
            TypeError,
        ):
            return {
                "error": "Google did not complete the connection. Retry in Settings."
            }, 502
