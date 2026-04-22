import os
import psycopg2
from psycopg2 import pool
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()

_pool: pool.SimpleConnectionPool | None = None


def init_db():
    global _pool
    kwargs = {}
    for key, env in [
        ("host", "PGHOST"),
        ("port", "PGPORT"),
        ("dbname", "PGDATABASE"),
        ("user", "PGUSER"),
        ("password", "PGPASSWORD"),
    ]:
        val = os.environ.get(env)
        if val:
            kwargs[key] = int(val) if key == "port" else val
    _pool = pool.SimpleConnectionPool(minconn=1, maxconn=10, **kwargs)


@contextmanager
def get_conn():
    conn = _pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)
