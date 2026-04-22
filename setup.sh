#!/bin/bash
# 문장 데이터 제작 시스템 초기 설정 스크립트
# 실행: bash setup.sh
set -e

CONDA_ENV="sentencemcp"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "  ${GREEN}✓${NC}  $1"; }
warn() { echo -e "  ${YELLOW}!${NC}  $1"; }
fail() { echo -e "  ${RED}✗${NC}  $1"; exit 1; }
title(){ echo -e "\n${YELLOW}=== $1 ===${NC}"; }

# ── 1. .env 확인 ─────────────────────────────────────────────
title "1. 환경 변수 확인"
if [ ! -f .env ]; then
    cp .env.example .env
    warn ".env 파일을 생성했습니다. 아래 값을 직접 입력해주세요."
    echo ""
    echo "  필수 항목:"
    echo "    PGPASSWORD      — PostgreSQL klcube 유저 비밀번호"
    echo "    OPENAI_API_KEY  — OpenAI API 키"
    echo "    ANTHROPIC_API_KEY — Anthropic API 키"
    echo "    JWT_SECRET      — 임의의 랜덤 문자열"
    echo ""
    read -p "  .env 편집 후 Enter를 누르면 계속합니다..."
fi

# .env 로드
set -a; source .env; set +a

[ -z "$PGPASSWORD" ]         && fail "PGPASSWORD가 비어 있습니다 (.env 확인)"
[ -z "$OPENAI_API_KEY" ]     && fail "OPENAI_API_KEY가 비어 있습니다 (.env 확인)"
[ -z "$ANTHROPIC_API_KEY" ]  && fail "ANTHROPIC_API_KEY가 비어 있습니다 (.env 확인)"
[ -z "$JWT_SECRET" ]         && fail "JWT_SECRET이 비어 있습니다 (.env 확인)"
ok ".env 로드 완료"

# ── 2. conda 환경 확인 ────────────────────────────────────────
title "2. conda 환경 확인"
if ! conda info --envs 2>/dev/null | grep -q "^${CONDA_ENV}"; then
    warn "conda 환경 '${CONDA_ENV}' 없음 — 생성합니다"
    conda create -n "$CONDA_ENV" python=3.12 -y
    ok "환경 생성 완료"
else
    ok "conda 환경 '${CONDA_ENV}' 확인"
fi

# ── 3. 패키지 설치 ────────────────────────────────────────────
title "3. 패키지 설치"
conda run -n "$CONDA_ENV" pip install -q -r requirements.txt
ok "패키지 설치 완료"

# ── 4. PostgreSQL 확인 및 설치 ───────────────────────────────
title "4. PostgreSQL 확인 및 설치"
if ! command -v psql &>/dev/null; then
    warn "PostgreSQL 없음 — 설치합니다"
    sudo apt-get update -q
    sudo apt-get install -y -q postgresql postgresql-contrib
    ok "PostgreSQL 설치 완료"
else
    ok "PostgreSQL 이미 설치됨"
fi

# PostgreSQL 서비스 동작 여부
if ! pg_isready -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -q 2>/dev/null; then
    warn "PostgreSQL이 응답하지 않습니다. 서비스를 시작합니다..."
    if command -v systemctl &>/dev/null; then
        sudo systemctl start postgresql
    elif command -v service &>/dev/null; then
        sudo service postgresql start
    else
        fail "PostgreSQL을 자동으로 시작할 수 없습니다. 수동으로 시작해주세요."
    fi
    sleep 2
fi
pg_isready -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -q || fail "PostgreSQL 연결 실패"
ok "PostgreSQL 연결 확인"

# ── 5. DB 유저 및 데이터베이스 생성 ──────────────────────────
title "5. DB 유저 / 데이터베이스 생성"

PGUSER_VAL="${PGUSER:-klcube}"
PGDB="${PGDATABASE:-sentencemcp}"

# klcube 유저 생성 (이미 있으면 패스)
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${PGUSER_VAL}'" \
    | grep -q 1 && warn "유저 '${PGUSER_VAL}' 이미 존재 — 비밀번호만 업데이트" \
               || sudo -u postgres psql -c "CREATE USER ${PGUSER_VAL};"
sudo -u postgres psql -c "ALTER USER ${PGUSER_VAL} PASSWORD '${PGPASSWORD}';"
sudo -u postgres psql -c "ALTER USER ${PGUSER_VAL} CREATEDB;" 2>/dev/null || true
ok "유저 '${PGUSER_VAL}' 준비 완료"

# 데이터베이스 생성 (이미 있으면 패스)
if sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${PGDB}'" \
    | grep -q 1; then
    warn "데이터베이스 '${PGDB}' 이미 존재 — 스킵"
else
    PGPASSWORD="$PGPASSWORD" psql -U "$PGUSER_VAL" -h "${PGHOST:-localhost}" \
        -d postgres -c "CREATE DATABASE ${PGDB};"
    ok "데이터베이스 '${PGDB}' 생성"
fi

# ── 6. 테이블 생성 (schema.sql) ───────────────────────────────
title "6. 테이블 생성"
PGPASSWORD="$PGPASSWORD" psql -U "$PGUSER_VAL" -h "${PGHOST:-localhost}" \
    -d "$PGDB" -f schema.sql -q
ok "테이블 생성 완료"

# ── 7. 관리자 계정 생성 ───────────────────────────────────────
title "7. 관리자 계정 생성"
echo "  관리자 계정을 생성합니다 (이미 있으면 스킵됩니다)"
read -p "  관리자 아이디 [admin]: " ADMIN_USER
ADMIN_USER="${ADMIN_USER:-admin}"
read -s -p "  관리자 비밀번호: " ADMIN_PASS
echo ""
[ -z "$ADMIN_PASS" ] && fail "비밀번호를 입력해주세요"

conda run -n "$CONDA_ENV" python - <<EOF
import os, sys
os.chdir("$SCRIPT_DIR")
from database import init_db
from services.db_service import create_user, get_user_by_username
init_db()
existing = get_user_by_username("${ADMIN_USER}")
if existing:
    print("  - 계정 '${ADMIN_USER}' 이미 존재 — 스킵")
else:
    create_user("${ADMIN_USER}", "${ADMIN_PASS}", "admin")
    print("  - 계정 '${ADMIN_USER}' 생성 완료")
EOF
ok "관리자 계정 준비 완료"

# ── 8. 통합 테스트 ────────────────────────────────────────────
title "8. 통합 테스트"
read -p "  테스트를 실행하시겠습니까? (y/N): " RUN_TEST
if [[ "$RUN_TEST" =~ ^[Yy]$ ]]; then
    conda run -n "$CONDA_ENV" python test_flow.py
    ok "모든 테스트 통과"
else
    warn "테스트 스킵"
fi

# ── 완료 ──────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}=== 설정 완료 ===${NC}"
echo ""
echo "  서버 실행:"
echo "    bash run.sh"
echo ""
echo "  또는:"
echo "    conda activate ${CONDA_ENV}"
echo "    uvicorn main:app --reload --port 8000 --host 0.0.0.0"
echo ""
echo "  브라우저: http://localhost:8000"
echo "  관리자 로그인: ${ADMIN_USER}"
echo ""
