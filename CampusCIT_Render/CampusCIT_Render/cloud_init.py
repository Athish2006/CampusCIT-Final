"""Idempotent initialization for a fresh managed PostgreSQL database."""
import os
from contextlib import closing
from db import ROOT, connect, seed, hash_password, verify_password

def initialize():
    password = os.environ.get("ADMIN_PASSWORD", "")
    if len(password) < 12 or password.lower() in {"campus@123", "campus@123456"}:
        raise RuntimeError("Set ADMIN_PASSWORD to a unique password of at least 12 characters in Render.")
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        # Lock schema setup and seeding together, including concurrent restarts.
        cur.execute("SELECT pg_advisory_xact_lock(542011)")
        cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
        seed(cur)
        cur.execute('SELECT user_id,password_hash,role FROM "user" WHERE email=%s', ("admin@campus.edu",))
        admin = cur.fetchone()
        if not admin or admin["role"] != "ADMIN":
            raise RuntimeError("This package expects the original CampusCIT administrator.")
        if not verify_password(password, admin["password_hash"]):
            cur.execute('UPDATE "user" SET password_hash=%s WHERE user_id=%s',
                        (hash_password(password), admin["user_id"]))
            cur.execute("DELETE FROM login_session WHERE user_id=%s", (admin["user_id"],))
    print("CampusCIT database ready.")

if __name__ == "__main__":
    initialize()
