"""Fixed local health and photo counts. No input from the public application."""

import http.client
import json
import os
import subprocess
import time
import uuid
from pathlib import Path


def counts():
    owner = uuid.UUID(Path("/run/bop-photo-owner").read_text().strip())
    query = f"""BEGIN READ ONLY;
    SET LOCAL statement_timeout = '5s';
    SELECT count(*) FILTER (WHERE a.type='IMAGE'),count(*) FILTER (WHERE a.type='VIDEO'),
    max(a."localDateTime"::date) FROM asset a JOIN "user" u ON a."ownerId"=u.id
    WHERE a."ownerId"='{owner}' AND u.status='active' AND a.visibility='timeline'
    AND a."deletedAt" IS NULL AND NOT a."isOffline" GROUP BY a."ownerId"; COMMIT;"""
    raw = subprocess.run(
        [
            "/usr/bin/docker",
            "exec",
            "-i",
            "immich_postgres",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "immich",
        ],
        input=query,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=10,
    )
    photos, videos, last = raw.stdout.strip().split("|")
    return f"{int(photos):,} photos · {int(videos):,} videos · Latest {last}"


def publish():
    data = {"asof": int(time.time())}
    try:
        data["immich"] = counts()
    except (ValueError, OSError, subprocess.SubprocessError):
        print("Photo counts unavailable")
    try:
        client = http.client.HTTPConnection("127.0.0.1", 8080, timeout=3)
        client.request("GET", "/v1/health")
        data["signal"] = client.getresponse().status == 204
        client.close()
    except (OSError, http.client.HTTPException):
        print("Signal health unavailable")
    p = Path("/var/lib/bop-indicators/local.new")
    p.write_text(json.dumps(data))
    p.chmod(0o640)
    os.replace(p, p.with_suffix(".json"))


if __name__ == "__main__":
    publish()
