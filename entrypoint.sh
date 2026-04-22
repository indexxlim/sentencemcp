#!/bin/bash
set -e

echo "=== DB 초기화 ==="
python - <<'EOF'
from database import init_db
init_db()
print("DB 초기화 완료")
EOF

# RUN_TESTS=1 이면 통합 테스트 실행 후 서버 기동
if [ "${RUN_TESTS:-0}" = "1" ]; then
    echo "=== 통합 테스트 ==="
    python test_flow.py
    echo "=== 테스트 완료 ==="
fi

echo "=== 서버 시작 (port 8000) ==="
exec uvicorn main:app --host 0.0.0.0 --port 8000
