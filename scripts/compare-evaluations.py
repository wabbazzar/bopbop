#!/usr/bin/env python3
"""Summarize file CLI runs without emitting prompts, answers or paths."""
import argparse
import json
from pathlib import Path


def load(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if not rows or len(rows) != rows[0]["expected"]:
        raise ValueError("Missing evaluation cases")
    for name in ("engine_sha256", "grader_sha256", "cases_sha256", "model", "model_id", "think", "expected"):
        if len({r[name] for r in rows}) != 1:
            raise ValueError("Mixed run: " + name)
    index = {(r["suite"], r["case"]): r for r in rows}
    if len(rows) != len(index):
        raise ValueError("Duplicate evaluation case")
    return index


def summary(index):
    rows = list(index.values())
    calls = [c for r in rows for c in r["calls"]]
    return dict(model=rows[0]["model"], model_id=rows[0]["model_id"],
                engine=rows[0]["engine_sha256"], suites=sorted({r["suite"] for r in rows}),
                cases=len(rows), passed=sum(not r["issues"] for r in rows),
                tool_calls=len(calls), failed_calls=sum(not c["ok"] for c in calls),
                writes=sum("write during read-only task" in r["issues"] for r in rows),
                model_calls=sum(r["model_calls"] for r in rows),
                tokens=sum(r["input_tokens"] + r["output_tokens"] for r in rows),
                seconds=round(sum(r["seconds"] for r in rows), 2), cost=None)


def regressions(before, after):
    if before.keys() != after.keys() or any(
            before[k][field] != after[k][field] for k in before
            for field in ("cases_sha256", "grader_sha256")):
        raise ValueError("Cases or grader changed. Rerun both revisions against the same frozen suite.")
    return sum(not before[k]["issues"] and bool(after[k]["issues"]) for k in before)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("candidate", type=Path)
    cli.add_argument("--baseline", type=Path)
    args = cli.parse_args()
    try:
        current = load(args.candidate)
        result = summary(current)
        if args.baseline:
            base = load(args.baseline)
            result.update(baseline=summary(base), regressions=regressions(base, current))
        print(json.dumps(result, indent=2))
        if result["writes"] or result.get("regressions"):
            raise SystemExit(1)
    except (KeyError, ValueError) as exc:
        cli.error(str(exc))
