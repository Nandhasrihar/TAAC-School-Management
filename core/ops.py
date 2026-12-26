"""Operations records (branches, logins, repairs, documents) kept in SQLite."""
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

DB = Path(os.environ.get("TAAC_DB", Path(__file__).resolve().parents[1] / "data" / "ops.db"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS branches(name TEXT PRIMARY KEY, address TEXT);
CREATE TABLE IF NOT EXISTS managers(username TEXT PRIMARY KEY, salt BLOB, hash BLOB);
CREATE TABLE IF NOT EXISTS bus_info(bus_id TEXT PRIMARY KEY, branch TEXT, fc_due TEXT, oil_last TEXT, oil_due TEXT, parking TEXT);
CREATE TABLE IF NOT EXISTS parking(name TEXT PRIMARY KEY, address TEXT, monthly_rent REAL);
CREATE TABLE IF NOT EXISTS repairs(id INTEGER PRIMARY KEY, day TEXT, bus_id TEXT, item TEXT, note TEXT, photo BLOB, status TEXT DEFAULT 'Open');
CREATE TABLE IF NOT EXISTS fills(id INTEGER PRIMARY KEY, day TEXT, bus_id TEXT, litres REAL, km REAL);
CREATE TABLE IF NOT EXISTS accidents(id INTEGER PRIMARY KEY, day TEXT, bus_id TEXT, driver_id TEXT, damage TEXT, cost REAL, photo BLOB);
CREATE TABLE IF NOT EXISTS drivers(driver_id TEXT PRIMARY KEY, name TEXT, phone TEXT, licence_no TEXT, licence_expiry TEXT,
 aadhaar_no TEXT, holder TEXT, bank TEXT, account_no TEXT, ifsc TEXT, photo BLOB, licence_file BLOB, aadhaar_file BLOB);
"""


def _connect():
    con = sqlite3.connect(DB, timeout=10)
    con.executescript(SCHEMA)
    return con


def run(sql, args=()):
    with closing(_connect()) as con, con:
        con.execute(sql, args)


def query(sql, args=()):
    with closing(_connect()) as con:
        return pd.read_sql(sql, con, params=args)


def upsert(table, key, values):
    """Insert or update one row. Table and column names come from code, never from users."""
    cols = list(values)
    sets = ",".join(f"{c}=excluded.{c}" for c in cols if c != key)
    run(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
        f"ON CONFLICT({key}) DO UPDATE SET {sets}", [values[c] for c in cols])


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)


def save_manager(username, password):
    salt = secrets.token_bytes(16)
    upsert("managers", "username", {"username": username, "salt": salt, "hash": _hash(password, salt)})


def check_manager(username, password):
    with closing(_connect()) as con:
        row = con.execute("SELECT salt, hash FROM managers WHERE username=?", (username,)).fetchone()
    return bool(row) and hmac.compare_digest(_hash(password, row[0]), row[1])
