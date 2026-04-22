import os
import sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))

from database import init_db
from services.db_service import create_user

init_db()

username = input("관리자 아이디: ").strip()
password = input("관리자 비밀번호: ").strip()

if not username or not password:
    print("아이디와 비밀번호를 입력하세요.")
    sys.exit(1)

create_user(username, password, "admin")
print(f"관리자 계정 '{username}' 생성 완료")
