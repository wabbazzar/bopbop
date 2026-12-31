"""Per-turn household dispatcher. Callers supply arguments, never authority."""

import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass

if __package__:
    from . import review
else:
    import review


def enabled(app, operation=None):
    selected = set(os.getenv("BOPBOP_HOME_TOOLS", "").split())
    key = f"{app}.{operation}"
    return (
        app in selected
        or key in selected
        or (
            operation is None
            and any(x.startswith(app + ".") and not x.startswith("-") for x in selected)
        )
    ) and "-" + key not in selected


class Stop(Exception):
    """Only use operator-written safe messages here."""

    def __init__(self, outcome, message, *, metric=None):
        self.outcome = outcome
        self.metric = metric
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class Tool:
    app: str
    name: str
    help: str
    fields: dict
    invoke: object
    effect: str = "read"
    version: int = 1
    # Result validation is owned by the adapter with knowledge of the record.
    verify: object = None
    # Only trusted app configuration can supply a specialist model label.
    advice_model: str = ""
    direct_only: bool = False
    # Distinguishes several intended writes with one tool in the same request.
    slot: str = ""

    @property
    def model_readable(self):
        return self.effect == "read" and not self.direct_only and not self.advice_model

    @property
    def key(self):
        return self.app + "." + self.name

    def describe(self):
        return {
            "app": self.app,
            "tool": self.name,
            "version": self.version,
            "description": self.help,
            "arguments": self.fields,
        }

    def check(self, args):
        if type(args) is not dict or set(args) != set(self.fields):
            raise Stop("invalid", "The tool needs different arguments.", metric="invalid_fields")
        for k, rule in self.fields.items():
            v = args[k]
            if (
                type(v) is not str
                or not v.strip()
                or len(v) > 1000
                or (isinstance(rule, list) and v not in rule)
                or (type(rule) is int and len(v) > rule)
            ):
                raise Stop("invalid", "The tool arguments did not pass validation.",
                           metric="invalid_blank" if type(v) is str and not v.strip() else "invalid_value")


# Only these verified writes can be revisited by explicit cross-chat recall.
REFERENCE_WRITES = {
    "memos": "memos.create_memo",
    "stirberry": "stirberry.stirberry_append_note",
}


def reference_scope(owner, operation, binding):
    # A legacy boolean grant says nothing about the connected app account.
    if not isinstance(binding, str) or not binding:
        return None
    return hashlib.sha256(json.dumps([owner, operation, binding]).encode()).hexdigest()


def forget_references(db, owner, app):
    """Invalidate recall on disconnect without breaking write retries or the journal."""
    db.execute(
        """UPDATE chat.operations SET receipt=json_remove(receipt, '$._scope')
           WHERE owner=? AND operation=? AND receipt IS NOT NULL""",
        (owner, REFERENCE_WRITES[app]),
    )


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS chat.operations(
        owner TEXT, request TEXT, operation TEXT, stamp INTEGER, intent TEXT,
        token TEXT, receipt TEXT, task TEXT, PRIMARY KEY(owner,request,operation))""")
    if "task" not in {r[1] for r in db.execute("PRAGMA chat.table_info(operations)")}:
        db.execute("ALTER TABLE chat.operations ADD COLUMN task TEXT")


class Task:
    def __init__(self, db, owner, request_id, model, authorize, *, correction=False):
        self.db, self.owner, self.request_id = db, owner, request_id
        self.model, self.authorize = model, authorize
        # Reuse the opaque task ID across a recovered write. Never log the
        # browser's request ID or the app's token in the review database.
        prior = (
            db.execute(
                "SELECT task FROM chat.operations WHERE owner=? AND request=? AND task IS NOT NULL LIMIT 1",
                (owner, request_id),
            ).fetchone()
            if request_id
            else None
        )
        self.id = prior[0] if prior else secrets.token_hex(12)
        self.start = time.monotonic()
        self.deadline = self.start + 78
        self.catalog = {}
        self.seen = set()
        self.correction = correction
        self.authorized_write = None
        self.pending = None
        self.partial = False
        self.max_calls = 8

    def add(self, tool):
        if (
            type(tool.version) is not int
            or tool.version != 1
            or tool.key in self.catalog
            or not all(
                re.fullmatch("[a-z][a-z_]{0,63}", s) for s in (tool.app, tool.name)
            )
            or any(
                not (
                    (type(rule) is int and 0 < rule <= 1000)
                    or (
                        type(rule) is list
                        and rule
                        and all(type(v) is str for v in rule)
                    )
                )
                for rule in tool.fields.values()
            )
        ):
            raise Stop("unavailable", "The app's tool version is incompatible.")
        self.catalog[tool.key] = tool

    def offer(self, apps):
        return [
            t.describe()
            for t in self.catalog.values()
            if t.model_readable and t.app in apps and self.authorize(t)
        ]

    def bind(self, key, args, *, approved=False):
        """Called only from a server-resolved user intent or stored confirmation."""
        self.authorized_write = (key, json.dumps(args, sort_keys=True), approved)

    def proposal(self, obj, allowed):
        if (
            type(obj) is not dict
            or set(obj) != {"app", "tool", "arguments", "version"}
            or type(obj["version"]) is not int
            or obj["version"] != 1
            or type(obj["app"]) is not str
            or type(obj["tool"]) is not str
            or not re.fullmatch(r"[a-z_]+", obj["tool"])
            or obj["app"] not in allowed
        ):
            raise Stop("invalid", "The model requested an unsupported operation.")
        return self.call(
            obj["app"] + "." + obj["tool"], obj["arguments"], route="model"
        )

    def reserve(self, tool, args, binding):
        if not self.request_id:
            raise Stop("denied", "Reload Chat before making a change.")
        if (
            self.authorized_write is None
            or self.authorized_write[:2] != (tool.key, json.dumps(args, sort_keys=True))
            or (
                tool.effect not in {"append", "create", "schedule", "control"}
                and not self.authorized_write[2]
            )
        ):
            raise Stop("approval", "This change requires your approval.")
        digest = hashlib.sha256(
            json.dumps([binding, tool.version, args], sort_keys=True).encode()
        ).hexdigest()
        target = (self.owner, self.request_id, tool.key + tool.slot)
        cursor = self.db.execute(
            "INSERT OR IGNORE INTO chat.operations VALUES(?,?,?,?,?,?,NULL,?)",
            (*target, int(time.time()), digest, secrets.token_hex(16), self.id),
        )
        row = self.db.execute(
            "SELECT intent,token,receipt,task FROM chat.operations WHERE owner=? AND request=? AND operation=?",
            target,
        ).fetchone()
        self.db.commit()
        if row[0] != digest:
            raise Stop("stale", "The original request has changed. Check the app.")
        self.id = row[3] or self.id
        saved = json.loads(row[2]) if row[2] else None
        if saved is not None:
            saved.pop("_scope", None)
        return row[1], saved, not cursor.rowcount

    def call(self, key, args, route="rules"):
        tool = self.catalog.get(key)
        if tool is None:
            raise Stop(
                "unavailable", "This operation isn't connected for your account."
            )
        start = time.monotonic()
        outcome = "unavailable"
        size = 0
        retry = verified = False
        token = None
        usage = {}
        try:
            if start > self.deadline or len(self.seen) >= self.max_calls:
                raise Stop("limit", "The app request reached its time or step limit.")
            binding = self.authorize(tool)
            if not binding or (route == "model" and not tool.model_readable):
                raise Stop("denied", "Access to this operation is unavailable.")
            tool.check(args)
            signature = (key, json.dumps(args, sort_keys=True))
            if signature in self.seen:
                raise Stop("limit", "Stopped a repeated tool call.")
            self.seen.add(signature)
            saved = None
            if tool.effect != "read":
                token, saved, retry = self.reserve(tool, args, binding)
                if retry and saved is None and tool.effect in ("create", "control"):
                    raise Stop(
                        "unknown",
                        "That request is unverified. Check the app before making another change.",
                    )
                if not tool.verify or self.authorize(tool) != binding:
                    raise Stop("stale", "The connection changed. Check the app.")
            result = saved if saved is not None else tool.invoke(args, token)
            if (
                type(result) is not dict
                or not result
                or self.authorize(tool) != binding
            ):
                raise Stop(
                    "unknown" if token else "denied",
                    "The connection changed. Check the app.",
                )
            encoded = json.dumps(result, allow_nan=False)
            size = len(encoded.encode())
            if size > 65536 or (tool.verify and not tool.verify(args, result)):
                raise ValueError
            if token and saved is None:
                if REFERENCE_WRITES.get(tool.app) == tool.key:
                    # Keep provenance in the existing receipt, never in a tool response.
                    encoded = json.dumps(
                        dict(result, _scope=reference_scope(self.owner, key, binding)),
                        allow_nan=False,
                    )
                self.db.execute(
                    "UPDATE chat.operations SET receipt=? WHERE owner=? AND token=?",
                    (encoded, self.owner, token),
                )
                self.db.commit()
            if tool.name == "consult":
                raw = result.get("usage")
                if isinstance(raw, dict):
                    usage = {
                        k: v
                        for k, v in raw.items()
                        if k in ("in", "out", "cost")
                        and type(v) in (int, float)
                        and 0 <= v < 10**9
                    }
            verified = True
            self.partial |= result.get("partial") is True
            outcome = "partial" if result.get("partial") is True else "completed"
            return result
        except Stop as exc:
            outcome = exc.metric or exc.outcome
            raise
        except (OSError, TimeoutError, KeyError, ValueError, IndexError, TypeError):
            outcome = "unknown" if token else "unavailable"
            raise Stop(
                outcome,
                "I couldn't verify the change. Check the app before retrying."
                if token
                else "I couldn't get a verified result from the app.",
            ) from None
        finally:
            review.operation(
                self.id,
                tool.app,
                tool.name,
                tool.version,
                "advice" if tool.advice_model else route,
                tool.advice_model or (self.model if route in ("model", "agent") else "rules"),
                start,
                outcome,
                size,
                retry,
                verified,
                self.correction,
                usage,
            )

    def finish(self, outcome):
        review.operation(
            self.id,
            "household",
            "task",
            1,
            "result",
            self.model,
            self.start,
            outcome,
            0,
            False,
            outcome == "completed",
            self.correction,
        )
