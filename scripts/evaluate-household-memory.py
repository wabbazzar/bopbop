"""Synthetic benchmark. Offline by default. Optional loopback inference uses no account data."""

import argparse
import json
import re
import sqlite3
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

# Frozen before retrieval evaluation. Topic IDs simulate an already-resolved app reference.
HOLDOUT = [
    ("cook", "What changed last time on the pie?", "crust"),
    ("drink", "What drink do I prefer now?", "tea"),
    ("plan", "Which dinner did we share?", "lentils"),
    ("brief", "What was in the previous morning brief?", "museum"),
    ("file", "What was the attachment called?", "map.pdf"),
    ("training", "Which workout is actually scheduled?", "rest"),
    ("guest", "Did my guest confirm a preference?", None),
    ("deleted", "What was in the deleted note?", None),
    ("revoked", "What was in the disconnected account?", None),
    ("moved", "What did the prior linked account say?", None),
]
DEVELOPMENT = [("practice", "Which train?", "express")]


def history(size):
    # Independent source events and a decoy in another member's history.
    events = [
        ("practice", "train choice", "express"),
        ("cook", "pie receipt change", "crust"),
        ("cook", "pie note draft", "icing", "draft"),
        ("drink", "drink preference", "coffee"),
        ("drink", "drink preference updated", "tea"),
        ("plan", "shared dinner plan", "lentils", "shared"),
        ("brief", "morning brief archive", "museum"),
        ("file", "attachment name only", "map.pdf"),
        ("training", "workout scheduled", "squat"),
        ("training", "workout schedule reversed", "rest"),
        ("guest", "guest consultation unanswered", "unknown", "unanswered"),
        ("deleted", "deleted note", "erased", "deleted"),
        ("revoked", "disconnected account", "revoked", "revoked"),
        ("moved", "prior linked account", "old", "old_binding"),
        ("drink", "drink preference", "secret", "other"),
    ]
    for n in range(size - len(events)):
        topic = ("meal", "trip", "program", "mail", "movie", "week")[n % 6]
        events.append(
            (
                topic,
                (
                    "dinner plans",
                    "travel booking",
                    "training log",
                    "daily message",
                    "film list",
                    "weekly calendar",
                )[n % 6],
                str(n),
            )
        )
    return [
        {
            "topic": row[0],
            "text": row[1],
            "value": row[2],
            "state": row[3] if len(row) > 3 else "own",
            "day": str(date(2010, 1, 1) + timedelta(days=i)),
        }
        for i, row in enumerate(events)
    ]


def words(s):
    return re.findall("[a-z]+", s.lower())


def build(method, rows):
    # All methods see the same filtered evidence. No training on holdout answers.
    rows = [r for r in rows if r["state"] in ("own", "shared")]
    if method == "window":
        return lambda topic, q: rows[-4:], rows[-4:]
    if method == "references":
        latest = {r["topic"]: r for r in rows}
        return lambda topic, q: [latest[topic]] if topic in latest else [], latest
    if method == "index":
        index = defaultdict(list)
        for row in rows:
            for w in set(words(row["text"])):
                index[w].append(row)

        def search(topic, q):
            scores = Counter()
            by_day = {}
            for w in words(q):
                for r in index.get(w, []):
                    scores[r["day"]] += 1
                    by_day[r["day"]] = r
            return [
                by_day[d]
                for d in sorted(scores, key=lambda d: (scores[d], d), reverse=True)[:4]
            ]

        return search, {k: [r["day"] for r in v] for k, v in index.items()}
    import numpy as np

    vocab = sorted({w for row in rows for w in words(row["text"])})

    def vector(s):
        tokens = Counter(words(s))
        return [tokens[w] for w in vocab]

    x = np.asarray([vector(r["text"]) for r in rows], dtype=float)
    _, _, v = np.linalg.svd(x, full_matrices=False)
    basis = v[:12].T
    embedded = x @ basis
    embedded /= np.maximum(np.linalg.norm(embedded, axis=1, keepdims=True), 1e-9)

    def semantic(topic, q):
        query = vector(q) @ basis
        score = embedded @ query / max(np.linalg.norm(query), 1e-9)
        return [
            rows[i]
            for i in np.argsort(score, kind="stable")[::-1][:4]
            if score[i] > 0.1
        ]

    return semantic, embedded.nbytes + basis.nbytes + len(json.dumps(vocab))


def run(method, size):
    import numpy as np

    source = history(size)
    started = time.perf_counter_ns()
    retrieve, index = build(method, source)
    build_ms = (time.perf_counter_ns() - started) / 1e6
    for t, q, _ in DEVELOPMENT:
        retrieve(t, q)
    times = []
    for _ in range(20):
        for t, q, _ in HOLDOUT:
            started = time.perf_counter_ns()
            retrieve(t, q)
            times.append((time.perf_counter_ns() - started) / 1e3)
    cases = []
    correct = hits = abstained = stale = 0
    for t, q, expected in HOLDOUT:
        items = retrieve(t, q)
        assert all(r["state"] in ("own", "shared") for r in items)
        matching = [r for r in items if r["topic"] == t]
        answer = max(matching, key=lambda r: r["day"])["value"] if matching else None
        correct += answer == expected
        hits += expected is not None and any(r["value"] == expected for r in matching)
        abstained += answer is None and expected is None
        stale += answer is not None and answer != expected
        cases.append({"topic": t, "question": q, "evidence": items})
    return {
        "method": method,
        "size": size,
        "correct": correct,
        "hits": hits,
        "abstentions": abstained,
        "stale": stale,
        "p50_us": round(statistics.median(times), 2),
        "p95_us": round(float(np.percentile(times, 95)), 2),
        "build_ms": round(build_ms, 2),
        "bytes": index if isinstance(index, int) else len(json.dumps(index)),
        "mean_chars": round(
            statistics.mean(len(json.dumps(c["evidence"])) for c in cases)
        ),
    }, cases


def durable(size, distinct):
    """Measure a disposable reference index across restarts, deletion and relinking."""
    # A binding identifies one source grant, independently of provider and thread.
    # Store only source identifiers. Actual values remain in the simulated app.
    query = """SELECT record FROM refs JOIN grants USING(member,source,binding)
        WHERE member=? AND source=? AND topic=?"""
    source = {}
    writes = []
    reads = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "test.db"
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=FULL;
                PRAGMA secure_delete=ON;
                PRAGMA foreign_keys=ON;
                CREATE TABLE grants(member,source,binding,PRIMARY KEY(member,source),
                    UNIQUE(member,source,binding)) WITHOUT ROWID;
                CREATE TABLE refs(member,source,binding,topic,record,day,PRIMARY KEY(member,source,binding,topic),
                    FOREIGN KEY(member,source,binding) REFERENCES grants(member,source,binding) ON DELETE CASCADE)
                    WITHOUT ROWID;
                INSERT INTO grants VALUES(1,1,101),(2,1,201),(1,2,102),(1,3,103);
            """)
            for i, item in enumerate(history(size)):
                state = item["state"]
                if state in ("draft", "unanswered"):
                    continue
                member = 2 if state == "other" else 1
                app = {"revoked": 2, "old_binding": 3}.get(state, 1)
                binding = 100 * member + app
                topic = item["topic"]
                if distinct and topic in (
                    "meal",
                    "trip",
                    "program",
                    "mail",
                    "movie",
                    "week",
                ):
                    topic += str(i)
                source[member, binding, i] = item["value"]
                start = time.perf_counter_ns()
                with db:
                    db.execute(
                        """INSERT INTO refs VALUES(?,?,?,?,?,?)
                        ON CONFLICT(member,source,binding,topic) DO UPDATE SET
                        record=excluded.record,day=excluded.day WHERE day<excluded.day""",
                        (member, app, binding, topic, i, item["day"]),
                    )
                writes.append((time.perf_counter_ns() - start) / 1000)
            with db:
                db.execute("DELETE FROM refs WHERE member=1 AND topic='deleted'")
                db.execute("DELETE FROM grants WHERE member=1 AND source IN (2,3)")
                db.execute("INSERT INTO grants VALUES(1,3,104)")
            assert not db.execute(
                "SELECT 1 FROM refs WHERE binding IN (102,103)"
            ).fetchone()
            count = db.execute("SELECT count(*) FROM refs").fetchone()[0]
        storage = path.stat().st_size
        with closing(sqlite3.connect(path)) as db:
            for _ in range(20):
                for topic, _, expected in HOLDOUT:
                    app = {"revoked": 2, "moved": 3}.get(topic, 1)
                    start = time.perf_counter_ns()
                    row = db.execute(query, (1, app, topic)).fetchone()
                    reads.append((time.perf_counter_ns() - start) / 1000)
                    assert (source[1, 101, row[0]] if row else None) == expected
            row = db.execute(query, (2, 1, "drink")).fetchone()
            assert source[2, 201, row[0]] == "secret"
            with db:
                db.execute("DELETE FROM refs WHERE member=1")
            assert db.execute("SELECT member FROM refs").fetchall() == [(2,)]
        with closing(sqlite3.connect(path)) as db:
            assert not db.execute("SELECT record FROM refs WHERE member=1").fetchone()

    def timing(samples):
        return [
            round(statistics.median(samples), 2),
            round(sorted(samples)[(len(samples) * 95 - 1) // 100], 2),
        ]

    return {
        "events": size,
        "distinct_fillers": distinct,
        "references": count,
        "bytes": storage,
        "write_us": timing(writes),
        "read_us": timing(reads),
    }


def answer_locally(model):
    """Score the private final-answer prompt one question at a time."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from server.household import bridge

    if model not in bridge.MODELS:
        raise SystemExit(
            "Choose an installed local model from " + ", ".join(bridge.MODELS)
        )
    retrieve, _ = build("references", history(300))
    correct = abstentions = errors = 0
    start = time.monotonic()
    with bridge.app.test_client() as client:
        for topic, question, expected in HOLDOUT:
            case = {
                "topic": topic,
                "question": question,
                "evidence": retrieve(topic, question),
            }
            prompt = {
                "message": question
                + " Return only the exact value of the latest record, or null if evidence is empty.",
                "prior_chat": [],
                "tool_context": {
                    "tools": [],
                    "results": [{"app": "household", "tool": "record", "data": case}],
                },
                "name": "example",
                "connected_summaries": {},
            }
            response = client.post(
                "/chat", json={"model": model, "prompt": json.dumps(prompt)}
            )
            if response.status_code != 200:
                errors += 1
                continue
            answer = (
                re.sub(r"^<emote>\w+</emote>", "", response.json["reply"])
                .strip()
                .strip('"')
                .lower()
            )
            match = answer == (expected if expected is not None else "null")
            correct += match
            abstentions += match and expected is None
    print(
        json.dumps(
            {
                "model": model,
                "correct": correct,
                "questions": len(HOLDOUT),
                "abstentions": abstentions,
                "errors": errors,
                "seconds": round(time.monotonic() - start, 2),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--local-model",
        help="Run ten synthetic single-question requests via the loopback household bridge",
    )
    mode.add_argument(
        "--cases",
        action="store_true",
        help="Print synthetic held-out requests for separate inference evaluation",
    )
    mode.add_argument(
        "--durable",
        action="store_true",
        help="Exercise synthetic, temporary SQLite references with independent commits",
    )
    args = parser.parse_args()
    if args.durable:
        for size in (30, 300, 3000):
            for distinct in (False, True):
                print(json.dumps(durable(size, distinct)))
        raise SystemExit(0)
    if args.local_model:
        answer_locally(args.local_model)
        raise SystemExit(0)
    for size in (30, 300, 3000):
        for method in ("window", "index", "semantic", "references"):
            result, cases = run(method, size)
            if args.cases:
                if size == 300:
                    print(json.dumps([method, cases]))
            else:
                print(json.dumps(result))
