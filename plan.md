# 문장 데이터 제작 시스템 계획

## Context

`/home/klcube/lim/mcp/makingdata`에 문장 데이터 수집/생성 플랫폼 구축.
작업자가 AI 도움을 받아 문장을 생성·제출하고, 관리자가 작업 현황을 모니터링하는 시스템.
기존 `text2gloss`의 FastAPI + psycopg2 패턴 재사용. OpenAI로 초안 생성, Claude로 검토.
MCP 서버는 PostgreSQL 조회 도구를 노출해 AI agent가 DB에 접근 가능.

---

## 디렉토리 구조

```
makingdata/
├── main.py                  # FastAPI 앱 진입점 (Jinja2 + lifespan)
├── database.py              # psycopg2 커넥션 풀
├── auth.py                  # JWT (cookie 기반)
├── models.py                # Pydantic 모델
├── routers/
│   ├── auth.py              # POST /login, GET /logout
│   ├── worker.py            # GET /worker, GET+POST /worker/task/{id}
│   └── admin.py             # GET /admin, /admin/tasks, /admin/sentences
├── services/
│   ├── ai_service.py        # OpenAI(초안) + Claude(검토) API 호출
│   └── db_service.py        # CRUD 함수들
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── worker/
│   │   ├── index.html       # 할당 task 목록
│   │   └── task.html        # 문장 생성 작업 화면
│   └── admin/
│       ├── index.html       # 대시보드 (작업자별 통계)
│       ├── tasks.html       # task 생성/관리
│       └── sentences.html   # 전체 문장 검토/승인
├── mcp_server/
│   └── server.py            # MCP 서버 (DB 조회 tools)
├── schema.sql               # DB 초기화 스크립트
└── .env.example
```

---

## DB 스키마 (`schema.sql`)

```sql
-- 계정 (작업자 + 관리자 통합)
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR NOT NULL,
    role VARCHAR(10) NOT NULL CHECK (role IN ('worker', 'admin')),
    created_at TIMESTAMP DEFAULT NOW()
);

-- 작업 단위 (관리자가 생성, 예: "일상 대화 100문장")
CREATE TABLE tasks (
    id SERIAL PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    description TEXT,
    topic VARCHAR(100),          -- AI 프롬프트에 사용할 주제
    target_count INT DEFAULT 100,
    status VARCHAR(10) DEFAULT 'active' CHECK (status IN ('active', 'closed')),
    created_by INT REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW()
);

-- 작업자-task 할당
CREATE TABLE task_assignments (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id),
    worker_id INT REFERENCES users(id),
    UNIQUE(task_id, worker_id)
);

-- 생성된 문장 데이터
CREATE TABLE sentences (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id),
    worker_id INT REFERENCES users(id),
    prompt_input TEXT,           -- 작업자가 입력한 힌트/맥락
    ai_draft TEXT,               -- OpenAI가 생성한 초안
    final_text TEXT,             -- 작업자가 확정한 최종 문장
    ai_review TEXT,              -- Claude 검토 의견
    quality_score FLOAT,         -- Claude가 매긴 품질 점수 (0~1)
    status VARCHAR(15) DEFAULT 'draft'
        CHECK (status IN ('draft', 'submitted', 'approved', 'rejected')),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- AI API 호출 로그
CREATE TABLE ai_logs (
    id SERIAL PRIMARY KEY,
    sentence_id INT REFERENCES sentences(id),
    model VARCHAR(50),
    role VARCHAR(15),            -- 'generator' | 'reviewer'
    tokens_used INT,
    created_at TIMESTAMP DEFAULT NOW()
);
```

---

## 핵심 구현 상세

### 1. Auth (`auth.py`)
- `bcrypt`로 비밀번호 해시, `python-jose`로 JWT
- JWT를 HttpOnly cookie에 저장
- FastAPI Depends로 `get_current_user()` 의존성 주입
- role 체크: `require_role("admin")` 데코레이터

### 2. AI Service (`services/ai_service.py`)
```python
# OpenAI로 문장 초안 생성
async def generate_draft(topic: str, prompt_input: str) -> str:
    client = openai.AsyncOpenAI(api_key=OPENAI_API_KEY)
    ...

# Claude로 품질 검토
async def review_sentence(sentence: str) -> dict:  # {review, score}
    client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    ...
```

### 3. Worker 화면 (`/worker/task/{id}`)
- 작업자가 힌트 입력 → OpenAI 초안 생성 (HTMX 비동기)
- 초안 수정 → 제출 시 Claude 자동 검토
- 품질 점수와 검토 의견 표시 후 최종 확정

### 4. Admin 화면 (`/admin`)
- 대시보드: 작업자별 제출 수 / 승인 수 / 점수 평균
- Task 관리: 생성, 작업자 할당, 마감
- 문장 검토: status 필터, approve/reject 버튼

### 5. MCP Server (`mcp_server/server.py`)
```
Tools:
- query_sentences(worker_id?, task_id?, status?) → 문장 목록 조회
- get_worker_stats(worker_id) → 작업자 통계
- get_tasks(status?) → task 목록
- approve_sentence(sentence_id, approved: bool)
```
`mcp[cli]` 라이브러리 사용 (기존 mcp-server-demo 패턴 참고)

---

## 환경변수 (`.env`)

```
PGHOST=localhost
PGPORT=5432
PGDATABASE=makingdata
PGUSER=...
PGPASSWORD=...
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
JWT_SECRET=...
```

---

## 구현 순서

1. `schema.sql` — DB 테이블 생성
2. `database.py` — psycopg2 커넥션 풀 (기존 text2gloss 패턴 재사용)
3. `auth.py` + `routers/auth.py` — 로그인/로그아웃
4. `services/db_service.py` — CRUD 함수
5. `services/ai_service.py` — OpenAI + Claude 호출
6. `routers/worker.py` + 템플릿
7. `routers/admin.py` + 템플릿
8. `mcp_server/server.py` — MCP tools
9. `main.py` — 앱 조립 + lifespan

---

## 검증 방법

```bash
cd /home/klcube/lim/mcp/makingdata
# DB 초기화
psql -f schema.sql

# 서버 실행
uvicorn main:app --reload --port 8000

# 테스트
# 1. /login 으로 admin/worker 계정 로그인
# 2. 관리자로 task 생성 후 작업자 할당
# 3. 작업자로 로그인 → 힌트 입력 → AI 초안 생성 확인
# 4. Claude 검토 점수 표시 확인
# 5. 관리자 대시보드에서 제출 통계 확인
# 6. MCP 서버 별도 실행: python mcp_server/server.py
```

---

## 재사용할 기존 코드

- DB 커넥션 패턴: `/home/klcube/lim/mcp/text2gloss/data/insert_to_pg.py`
- FastAPI lifespan 패턴: `/home/klcube/lim/mcp/text2gloss/api.py`
- 환경변수 설정: `/home/klcube/lim/mcp/.env`

