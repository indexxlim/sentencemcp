import os
from database import init_db
from auth import hash_password
from database import get_conn
init_db()
with get_conn() as conn:
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET password_hash = %s WHERE username = 'indexx'", (hash_password('1234'),))
print('완료')
