"""One library per trust boundary. No model, network or terminal access here."""

import base64
import hashlib
import io
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager, closing
from pathlib import Path

DAY = 86400
MAX_FILE = 32 * 1024**2
PRIVATE_MAX = 64 * 1024**2


def private_path():
    return Path(
        os.environ.get("BOPBOP_ARTIFACTS", "~/.local/state/bop-terminal/artifacts")
    ).expanduser()


def member_path(state, member):
    return state / "artifacts" / hashlib.sha256(member.encode()).hexdigest()


def clean(value, length=150):
    if not isinstance(value, str):
        raise ValueError("Expected text.")
    return " ".join(
        re.sub(r"[\x00-\x1f\x7f/\\\u202a-\u202e\u2066-\u2069]", " ", value).split()
    )[:length]


def extension(name):
    suffix = Path(name).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix) else ""


@contextmanager
def library(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "index.db", timeout=8)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS files(
          id TEXT PRIMARY KEY, digest TEXT UNIQUE, name TEXT, title TEXT,
          size INTEGER, stamp REAL, saved INTEGER, batch TEXT, content BLOB)""")
        db.execute("""CREATE TABLE IF NOT EXISTS uses(
          id TEXT REFERENCES files(id) ON DELETE CASCADE, source TEXT, project TEXT,
          stamp REAL, PRIMARY KEY(id,source,project))""")
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "DELETE FROM files WHERE saved=0 AND stamp<=?", (time.time() - 30 * DAY,)
        )
        yield db


def put(root, data, name, source, project="", *, title="", batch="", private=False):
    cap = PRIVATE_MAX if private else MAX_FILE
    if not 0 < len(data) <= cap:
        raise ValueError(f"Choose a nonempty file up to {cap // 1024**2} MB.")
    name = clean(name)
    if name in ("", ".", ".."):
        raise ValueError("Choose a file name.")
    digest = hashlib.sha256(data).hexdigest()
    with library(root) as db:
        now = time.time()
        row = db.execute("SELECT id FROM files WHERE digest=?", (digest,)).fetchone()
        if row:
            ref = row["id"]
            db.execute("UPDATE files SET stamp=? WHERE id=?", (now, ref))
        else:
            count, used = db.execute(
                "SELECT COUNT(*),coalesce(sum(size),0) FROM files"
            ).fetchone()
            if count >= 3000 or used + len(data) > (4 if private else 1) * 1024**3:
                raise ValueError("Library full. Delete a file to free space.")
            ref = secrets.token_hex(16)
            db.execute(
                "INSERT INTO files VALUES(?,?,?,?,?,?,0,?,?)",
                (
                    ref,
                    digest,
                    name,
                    clean(title) or name,
                    len(data),
                    now,
                    clean(batch),
                    data,
                ),
            )
        db.execute(
            "INSERT OR REPLACE INTO uses VALUES(?,?,?,?)",
            (ref, clean(source, 80), clean(project, 80), now),
        )
    return ref


def fetch(root, ref):
    with library(root) as db:
        row = db.execute("SELECT name,content FROM files WHERE id=?", (ref,)).fetchone()
        if not row:
            raise FileNotFoundError
        return tuple(row)


_image_slots = threading.BoundedSemaphore(2)


def _thumbnail(data):
    # Pillow belongs to the web services. CLI publishing needs only stdlib.
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP", "AVIF")) as src:
        if src.width * src.height > 24_000_000:
            return None
        src.thumbnail((200, 200))
        image = ImageOps.exif_transpose(src).convert("RGBA")
        image.info.clear()
        output = io.BytesIO()
        image.save(output, "WEBP", quality=82)
        return {"image": base64.b64encode(output.getvalue()).decode("ascii")}


def thumbnails(root, refs):
    if not isinstance(refs, list) or not 1 <= len(refs) <= 8 or not all(
        isinstance(ref, str) and re.fullmatch("[0-9a-f]{32}", ref) for ref in refs
    ):
        raise ValueError("Choose up to eight files.")
    result = {}
    for ref in dict.fromkeys(refs):
        # Never hold the library write lock during image decoding, or read
        # an entire batch of full-resolution images into memory at once.
        with library(root) as db:
            row = db.execute("SELECT name FROM files WHERE id=?", (ref,)).fetchone()
            if not row:
                continue
            if extension(row["name"]) not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"):
                raw = db.execute("SELECT substr(content,1,4096) FROM files WHERE id=?", (ref,)).fetchone()[0]
                if b"\x00" not in raw:
                    result[ref] = {"text": raw.decode("utf-8", "replace")}
                continue
        try:
            with _image_slots:
                result[ref] = _thumbnail(fetch(root, ref)[1])
        except Exception:
            # A damaged or unsupported file must not hide the rest of the batch.
            continue
    return result


def manage(root, body):
    action = body.get("action")
    if action == "thumbnails":
        return thumbnails(root, body.get("ids"))
    ref = body.get("id")
    with library(root) as db:
        if action == "list":
            items = {
                r["id"]: dict(r, uses=[])
                for r in db.execute(
                    "SELECT id,name,title,size,stamp,saved,batch FROM files ORDER BY stamp DESC"
                )
            }
            for r in db.execute("SELECT * FROM uses ORDER BY stamp DESC"):
                items[r["id"]]["uses"].append(
                    dict(source=r["source"], project=r["project"])
                )
            return {"items": list(items.values())}
        if not isinstance(ref, str):
            raise ValueError("Select a file.")
        if action == "save" and type(body.get("saved")) is bool:
            # Unstarring starts a fresh retention window.
            cur = db.execute(
                "UPDATE files SET saved=?,stamp=CASE WHEN saved=1 AND ?=0 THEN ? ELSE stamp END WHERE id=?",
                (body["saved"], body["saved"], time.time(), ref),
            )
        elif action == "rename" and (title := clean(body.get("title"))):
            cur = db.execute("UPDATE files SET title=? WHERE id=?", (title, ref))
        elif action == "delete":
            cur = db.execute("DELETE FROM files WHERE id=?", (ref,))
        else:
            raise ValueError("Check the requested change.")
        if not cur.rowcount:
            raise FileNotFoundError
        return {"ok": True}


def project(directory):
    here = Path(directory).resolve()
    return next(
        (p.name for p in (here, *here.parents) if (p / ".git").exists()), here.name
    )


if __name__ == "__main__":
    import argparse

    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="bopbop artifact")
    commands = parser.add_subparsers(dest="action", required=True)
    publish = commands.add_parser(
        "publish", help="Copy explicit deliverables to private Artifacts"
    )
    publish.add_argument("files", nargs="+", type=Path)
    publish.add_argument("--title", default="")
    publish.add_argument("--project", default=project(Path.cwd()))
    publish.add_argument(
        "--agent",
        default="Codex"
        if os.getenv("CODEX_THREAD_ID")
        else "Claude"
        if os.getenv("CLAUDECODE")
        else "CLI",
    )
    commands.add_parser("list")
    args = parser.parse_args()
    root = private_path()
    if args.action == "publish":
        batch = secrets.token_hex(12) if len(args.files) > 1 else ""
        for path in args.files:
            if not path.is_file() or not 0 < path.stat().st_size <= PRIVATE_MAX:
                parser.error(f"Choose a regular file up to 64 MB: {path}")
            print(
                put(
                    root,
                    path.read_bytes(),
                    path.name,
                    args.agent,
                    args.project,
                    title=args.title,
                    batch=batch,
                    private=True,
                ),
                path.name,
            )
    else:
        for item in manage(root, {"action": "list"})["items"]:
            print(item["id"], item["title"], item["uses"][0]["project"])


# A throwaway, opaque-origin frame for self-contained reports. No artifact
# bytes, cookies or URLs in this response. Only its own parent supplies HTML.
VIEWER = """<!doctype html><meta charset=utf-8><script>
addEventListener("message", function load(e) {
  if (e.source !== parent || typeof e.data !== "string") return;
  removeEventListener("message", load);
  document.open(); document.write(e.data); document.close();
});
</script>"""
VIEWER_CSP = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
)
