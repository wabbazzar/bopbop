"""One account-bound MCP invocation per socket activation. No model-controlled launch parameters."""

import ast
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ALLOWED = {
    "shredly": {
        "get_user_context": set(),
        "get_app_help": {"query"},
        "get_user_history": set(),
        "schedule_workout_on_date": {"scheduleId", "date"},
    },
    "memos": {
        "search_memos": ({"query"}, {"tag"}, {"view"}),
        "get_memo": {"memo_uid"},
        "create_memo": {"content"},
    },
}


def invoke(config, name, args):
    """Use the installed app's stdio server and validate discovery before calling it."""
    with subprocess.Popen(
        config["command"],
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", **config.get("env", {})},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:

        def rpc(number, method, params):
            data = {"jsonrpc": "2.0", "method": method, "params": params}
            if number:
                data["id"] = number
            proc.stdin.write(json.dumps(data).encode() + b"\n")
            proc.stdin.flush()
            if number:
                for _ in range(8):
                    message = json.loads(proc.stdout.readline(4000000))
                    if message.get("id") == number:
                        return message["result"]
                raise ValueError

        try:
            rpc(
                1,
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "BopBop", "version": "1"},
                },
            )
            rpc(None, "notifications/initialized", {})
            tools = rpc(2, "tools/list", {})["tools"]
            schema = next(t["inputSchema"] for t in tools if t["name"] == name)
            if (
                schema["type"] != "object"
                or set(args) - set(schema.get("properties", {}))
                or set(schema.get("required", [])) - set(args)
            ):
                raise ValueError
            response = rpc(3, "tools/call", {"name": name, "arguments": args})
            if response.get("isError"):
                raise ValueError
            content = response["content"][0]["text"]
            try:
                return json.loads(content)
            except ValueError:
                # The existing Memos server returns a Python literal.
                return ast.literal_eval(content)
        finally:
            proc.kill()


def execute(config, packet):
    app = packet["app"]
    settings = config[packet["member"]][app]
    op = packet["tool"]
    args = packet["arguments"]
    if type(args) is not dict or any(
        type(v) is not str or len(v) > 1000 for v in args.values()
    ):
        raise ValueError
    if op == "consult":
        agent = settings["agent"]
        if (
            set(args) != {"question"}
            or agent["provider"] != "local"
            or not agent["read_only"]
        ):
            raise ValueError
        answer = invoke(agent, agent["tool"], args)
        return {"advice": answer["advice"][:3000]}
    fields = ALLOWED[app][op]
    shapes = fields if isinstance(fields, tuple) else (fields,)
    if set(args) not in shapes or op not in settings["allow"]:
        raise ValueError
    if app == "shredly":
        if op == "get_user_history":
            args = {"days": 365, "limit": 500}
        if (
            op == "schedule_workout_on_date"
            and "get_user_schedule" not in settings["allow"]
        ):
            # Do not mutate if the member has no configured read-back path.
            raise ValueError
        result = invoke(settings, op, args)
        if op == "get_app_help":
            return {
                "matches": [
                    {
                        key: match["entry"][key][:600]
                        for key in (
                            "user_intent",
                            "ui_path",
                            "effect",
                            "reason_not_implemented",
                            "workaround",
                            "label_in_ui",
                            "route",
                        )
                        if isinstance(match["entry"].get(key), str)
                    }
                    for match in result["matches"][:3]
                ]
            }
        if op == "get_user_context":
            return {
                "today": result["today"],
                "todayWorkouts": [
                    {key: w[key] for key in ("title", "scheduleName", "week", "day")}
                    for w in result["todayWorkouts"]
                ],
                "workouts": [
                    {"id": r["id"], "name": r["name"]}
                    for k in ("activeSchedules", "otherSchedules", "upcomingSchedules")
                    for r in result[k]
                    if r["weeks"] == 1 and r.get("daysPerWeek") == 1
                ],
            }
        if op == "get_user_history":
            return {
                "truncated": result["truncated"],
                "rows": [
                    {
                        k: r.get(k)
                        for k in (
                            "date",
                            "workout_program_id",
                            "week_number",
                            "day_number",
                            "completed",
                            "reps",
                            "is_compound_parent",
                            "weight",
                            "weight_unit",
                            "exercise_name",
                        )
                    }
                    for r in result["rows"]
                ],
            }
        if result.get("saved") is not True or any(
            result.get(k) != v for k, v in args.items()
        ):
            raise ValueError
        check = invoke(
            settings, "get_user_schedule", {"scheduleId": args["scheduleId"]}
        )
        if check["found"] is not True:
            raise ValueError
        dates = check["schedule"]["scheduleMetadata"]["scheduledDates"]
        if type(dates) is not list or dates.count(args["date"]) != 1:
            raise ValueError
        return {k: result[k] for k in ("saved", "date", "scheduleId")}
    owner = settings["creator"]
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(owner)):
        raise ValueError
    if op == "get_memo":
        uid = args["memo_uid"]
        if not re.fullmatch("[a-zA-Z0-9_-]{1,128}", uid):
            raise ValueError
        item = invoke(settings, op, args)
        if (
            item["name"] != "memos/" + uid
            or item["creator"] != f"users/{owner}"
            or type(item["content"]) is not str
        ):
            raise ValueError
        return {"text": item["content"][:8000], "partial": len(item["content"]) > 8000}
    if op == "search_memos":
        view = args.get("view")
        if view is not None and view not in ("latest", "pinned"):
            raise ValueError
        if "tag" in args and not re.fullmatch(r"[\w-]{1,80}", args["tag"]):
            raise ValueError
        if "query" in args and not args["query"].strip():
            raise ValueError
        # This MCP has no pinned filter or controllable sort order. Inspect a
        # bounded first page, then rank by creation time, excluding other users.
        limit = 25 if view else 5
        filters = {} if view else args
        data = invoke(settings, op, dict(filters, creator_id=int(owner), limit=limit))
        rows = [m for m in data["memos"][:limit] if m["creator"] == f"users/{owner}"]
        if view == "pinned":
            if any(type(m["pinned"]) is not bool for m in rows):
                raise ValueError
            rows = [m for m in rows if m["pinned"]]
        if view:
            rows.sort(
                key=lambda m: datetime.fromisoformat(m["createTime"]), reverse=True
            )
        return {
            "items": [
                {
                    "name": m["name"],
                    "text": m["content"][:800]
                    + ("…" if len(m["content"]) > 800 else ""),
                }
                for m in rows[:5]
            ],
            "partial": bool(data.get("nextPageToken"))
            or len(data["memos"]) > limit
            or len(rows) > 5,
        }
    note = invoke(settings, op, dict(args, visibility="PRIVATE"))["memo"]
    if (
        note["creator"] != f"users/{owner}"
        or note["visibility"] != "PRIVATE"
        or note["content"] != args["content"]
    ):
        raise ValueError
    return {"name": note["name"], "private": True}


if __name__ == "__main__":
    try:
        data = execute(
            json.loads(
                (
                    Path(os.environ["CREDENTIALS_DIRECTORY"]) / "connectors.json"
                ).read_text()
            ),
            json.loads(sys.stdin.buffer.readline(16384)),
        )
        print(json.dumps(data, allow_nan=False))
    except (
        KeyError,
        ValueError,
        TypeError,
        OSError,
        StopIteration,
        IndexError,
        AttributeError,
        SyntaxError,
    ):
        # Never relay adapter exceptions, command output or environment.
        print("{}")
