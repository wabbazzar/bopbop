"""Exercise installed workers with synthetic records, isolated state and no app grants."""

import argparse
import json
import os
import re
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path


def request(web, models, selected, body):
    if selected in models.CLOUD:
        return web.cloud_chat(selected, json.dumps(body))
    return web.bridge(
        "chat",
        {
            "model": selected,
            "prompt": json.dumps({**body, "name": "", "connected_summaries": {}}),
        },
    )


def recall(web, models, selected, method, values):
    expected = {
        "cook": "crust",
        "drink": "tea",
        "plan": "lentils",
        "brief": "museum",
        "file": "map.pdf",
        "training": "rest",
        "guest": None,
        "deleted": None,
        "revoked": None,
        "moved": None,
    }
    start = time.monotonic()
    output, status = request(
        web,
        models,
        selected,
        {
            "message": "For each topic use only its latest matching dated record. Answer with the exact value or null when there is no matching evidence. Return one JSON object mapping topic to value. Never use another topic.",
            "prior_chat": [],
            "tool_context": {"tools": [], "results": values},
        },
    )
    match = re.search("{.*}", output.get("reply", ""), re.DOTALL)
    try:
        result = json.loads(match[0]) if match else None
    except ValueError:
        result = None
    scores = {"valid": isinstance(result, dict)}
    if scores["valid"]:
        scores.update(
            correct=sum(result.get(k, False) == v for k, v in expected.items()),
            abstentions=sum(
                v is None and result.get(k, False) is None for k, v in expected.items()
            ),
        )
    print(
        json.dumps(
            {
                "model": selected,
                "method": method,
                "seconds": round(time.monotonic() - start, 2),
                "status": status,
                "usage": output.get("usage"),
                **scores,
            }
        ),
        flush=True,
    )
    return status == 200


def exercise(web, models, toolbox, connected, selected):
    with closing(web.connect()) as db:
        task = toolbox.Task(
            db, "fixture", None, selected, lambda op: op.effect == "read"
        )
        reads = []
        calls = []
        counters = []

        def history(args, token):
            reads.append("get_user_history")
            return {
                "sessions": [
                    {
                        "date": "2026-12-15",
                        "exercises": ["Squat"],
                        "sets": 2,
                        "total_reps": 26,
                    },
                    {
                        "date": "2026-12-11",
                        "exercises": ["Squat"],
                        "sets": 2,
                        "total_reps": 20,
                    },
                ]
            }

        task.add(
            toolbox.Tool(
                "shredly",
                "get_user_history",
                "Last two completed workouts",
                {},
                history,
            )
        )

        def infer(body):
            result, status = request(web, models, selected, body)
            calls.append(int(result.get("retried") is True))
            counters.append(result.get("usage") or {})
            return result, status

        start = time.monotonic()
        question = "Use Shredly to explain how my most recent session differed from the previous session. Give the difference in repetitions and cite dates."
        try:
            reply = connected.private_answer(task, {"shredly"}, question, [], infer)
            # Markdown emphasis and nonbreaking date separators are display choices.
            reply = re.sub("[‐‑–]", "-", reply.replace("*", ""))
            cited = all(
                re.search(
                    rf"\b(?:2026-12-|12/|dec(?:ember)?\.?\s+){day}(?:st|th)?\b",
                    reply,
                    re.IGNORECASE,
                )
                for day in (11, 15)
            )
            ok = (
                cited
                and bool(
                    re.search(
                        r"(?<!\d)(?:6|six)\s+(?:more|additional|extra|reps?|repetitions?)\b|\+\s*6\b|(?:increase|increased|difference) (?:by |of )?6\b",
                        reply,
                        re.IGNORECASE,
                    )
                )
                and reads == ["get_user_history"]
            )
            outcome = "verified" if ok else "mismatch"
            if ok and reply.startswith("Shredly ·"):
                outcome = "verified by calculation"
        except toolbox.Stop as failure:
            ok = False
            outcome = failure.outcome
        print(
            json.dumps(
                {
                    "model": selected,
                    "seconds": round(time.monotonic() - start, 2),
                    "inference": len(calls) + sum(calls),
                    "retries": sum(calls),
                    "reads": len(reads),
                    "usage": {
                        k: sum(c[k] for c in counters)
                        for k in ("in", "out", "cost")
                        if counters and all(c.get(k) is not None for c in counters)
                    },
                    "result": outcome,
                }
            ),
            flush=True,
        )
        return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", type=Path, default=Path("/opt/bop-home/server"))
    parser.add_argument(
        "--model",
        action="append",
        help="Repeat for selected model IDs. Default tests all configured models.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        required=True,
        help="Make real model requests via the household sockets",
    )
    parser.add_argument(
        "--memory",
        action="store_true",
        help="Read synthetic cases from evaluate-household-memory.py --cases via stdin and report batch scores",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        sys.path.insert(0, str(args.installed.resolve()))
        Path(folder, "index.html").write_text("Synthetic test")
        os.environ.update(
            STATE_DIRECTORY=folder,
            WEB_ROOT=folder,
            ORIGIN="https://test.invalid",
            BRIDGE="/run/bop-bridge.sock",
        )
        import connected
        import models
        import toolbox
        import web

        catalog = [*models.MODELS, *models.CLOUD]
        if args.model and set(args.model) - set(catalog):
            parser.error("Unknown model")
        selected = args.model or catalog
        if args.memory:
            cases = [json.loads(line) for line in sys.stdin]
            if [case[0] for case in cases] != [
                "window",
                "index",
                "semantic",
                "references",
            ]:
                parser.error("Expected the four synthetic memory batches")
            completed = [
                recall(web, models, k, method, values)
                for k in selected
                for method, values in cases
            ]
        else:
            completed = [exercise(web, models, toolbox, connected, k) for k in selected]
        return all(completed)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
