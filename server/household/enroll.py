"""Provision an account once. Write the handoff only to a private file."""

import os
import secrets
import sqlite3
import sys
import time
from pathlib import Path

from argon2 import PasswordHasher


def enroll(db, user, target):
    if not user.isalpha() or not user.islower() or len(user) > 32:
        raise ValueError("Invalid account name")
    code = secrets.token_urlsafe(24)
    password = PasswordHasher(memory_cost=65536, time_cost=3, parallelism=2).hash(code)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO users(name,password,setup_until) VALUES(?,?,?)",
            (user, password, int(time.time()) + 7 * 86400),
        )
        with target.open("x") as f:
            f.write(code + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    enroll(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
