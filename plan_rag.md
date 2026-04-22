# 문장 데이터 제작 시스템 계획 (v3: 프롬프트 템플릿 + 문서 업로드 추가)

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

---

## [추가] 114 데이터 유사도 검사

### Context

작업자가 생성한 문장이 기존 114 재난안전 수어 데이터셋과 40% 이상 유사하면 안 됨.
유사도 점수를 별도로 저장하고 품질 점수에 반영해야 함.

**소스 데이터**: `/raid/aihub/114_재난안전정보전달을위한수어영상데이터/data`
- JSON 최상위 `"korean_text"` 키에 한국어 문장 저장
- Training ~16만 개 + Validation ~2만 개 ≈ 총 18만 문장

---

### 추가 파일 구조

```
makingdata/
├── data/
│   └── 114/
│       └── sentences.txt        # 추출된 한국어 문장 (줄당 1문장)
├── scripts/
│   ├── extract_114.py           # JSON → sentences.txt
│   └── build_vectordb.py        # sentences.txt → ChromaDB
└── services/
    └── similarity_service.py    # ChromaDB 조회 + 유사도 반환
```

---

### DB 스키마 변경

`sentences` 테이블에 컬럼 2개 추가:

```sql
ALTER TABLE sentences ADD COLUMN IF NOT EXISTS similarity_score FLOAT;
ALTER TABLE sentences ADD COLUMN IF NOT EXISTS similar_sentence TEXT;  -- 가장 유사한 114 문장
```

---

### 스크립트 (1회 실행)

**`scripts/extract_114.py`**
- training + validation 디렉토리 재귀 탐색
- `.json` 파일마다 `data["korean_text"]` 추출
- 중복 제거 후 `data/114/sentences.txt`에 저장 (줄당 1문장)

**`scripts/build_vectordb.py`**
- `sentences.txt` 로드
- `jhgan/ko-sroberta-multitask` (sentence-transformers) 로 임베딩
- ChromaDB에 `data/114/chroma_db/`에 저장
- 배치 처리 (1000개씩) 로 메모리 절약

---

### `services/similarity_service.py`

```python
_collection = None  # ChromaDB collection

def init_similarity():          # lifespan에서 호출
    ...

def check_similarity(text: str) -> tuple[float, str]:
    # (max_similarity_score, most_similar_sentence) 반환
    # ChromaDB query(n_results=1) → distance → cosine similarity
    ...
```

---

### 점수 반영 방식

- `similarity_score` (0~1): 114 데이터와의 최대 코사인 유사도
- `quality_score` (Claude 검토): 기존 그대로 유지
- **임계값 0.4 이상이면** 작업자 화면에 경고 표시 + 관리자 화면에 플래그

점수 계산:
```
if similarity_score >= 0.4:
    final_score = quality_score * (1.0 - similarity_score)  # 유사할수록 감점
else:
    final_score = quality_score  # 그대로
```
`quality_score` 컬럼 값을 `final_score`로 저장. `similarity_score`는 별도 컬럼.

---

### 수정 파일

| 파일 | 변경 내용 |
|------|----------|
| `schema.sql` | `similarity_score`, `similar_sentence` 컬럼 추가 |
| `services/db_service.py` | `submit_sentence()` 파라미터에 sim 추가 |
| `services/similarity_service.py` | 신규 |
| `routers/worker.py` | submit 시 `check_similarity()` 호출 후 점수 반영 |
| `main.py` | lifespan에 `init_similarity()` 추가 |
| `templates/worker/review_result.html` | 유사도 점수 + 경고 표시 |
| `templates/admin/sentences.html` | similarity_score 컬럼 추가 |
| `requirements.txt` | `sentence-transformers`, `chromadb` 추가 |
| `test_flow.py` | 유사도 검사 단계 추가 |

---

### 구현 순서

1. `scripts/extract_114.py` 작성 및 실행 → `data/114/sentences.txt` 생성
2. `requirements.txt`에 `sentence-transformers`, `chromadb` 추가
3. `scripts/build_vectordb.py` 작성 및 실행 → ChromaDB 구축
4. `services/similarity_service.py` 작성
5. `schema.sql` + DB 마이그레이션
6. `services/db_service.py` 수정
7. `routers/worker.py` 수정
8. `main.py` 수정
9. 템플릿 수정
10. `test_flow.py` 업데이트

---

### 검증

```bash
# 1. 데이터 추출
conda run -n makingdata python scripts/extract_114.py
wc -l data/114/sentences.txt  # 약 18만 줄 예상

# 2. 벡터 DB 구축 (시간 소요)
conda run -n makingdata python scripts/build_vectordb.py

# 3. 전체 테스트
conda run -n makingdata python test_flow.py
```

---

## [추가 v3] 프롬프트 템플릿 + 문서 업로드

### Context

작업자가 매번 프롬프트를 직접 타이핑하는 대신:
1. **프롬프트 템플릿**: 관리자가 자주 쓰는 프롬프트 유형(상황/맥락)을 task별로 미리 등록 → 작업자가 선택만 해서 사용
   - `text_logic`: task 전체에 적용되는 AI 생성 지시사항 (기존)
   - `prompt_templates`: 작업자가 선택하는 개별 상황/맥락 예시 (신규)
   - 예) task="일상 대화", 템플릿="카페에서 친구와 대화", "마트에서 쇼핑하는 상황" 등
2. **문서 업로드**: 파일(PDF/txt/docx)을 올리면 OpenAI 벡터스토어에 업로드 → `file_search` tool로 GPT가 문서를 직접 참조해서 문장 생성 (문서가 길어도 처리 가능)

---

### DB 변경

```sql
CREATE TABLE IF NOT EXISTS prompt_templates (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id) ON DELETE CASCADE,  -- NULL이면 전체 공통
    title VARCHAR(100) NOT NULL,
    content TEXT NOT NULL,
    created_by INT REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW()
);

-- sentences 테이블에 출처 추가 (마이그레이션)
ALTER TABLE sentences ADD COLUMN IF NOT EXISTS source_type VARCHAR(10) DEFAULT 'manual'
    CHECK (source_type IN ('manual', 'template', 'document'));
ALTER TABLE sentences ADD COLUMN IF NOT EXISTS source_filename TEXT;
```

---

### 수정/추가 파일

| 파일 | 변경 내용 |
|------|----------|
| `schema.sql` | `prompt_templates` 테이블 + `sentences` 컬럼 추가 |
| `services/db_service.py` | `create_template`, `list_templates(task_id)`, `delete_template` 추가 |
| `routers/worker.py` | `POST /worker/task/{id}/upload` 엔드포인트 추가 |
| `routers/admin.py` | `POST /admin/templates`, `DELETE /admin/templates/{id}` 추가 |
| `templates/worker/task.html` | 템플릿 선택 카드 + 파일 업로드 버튼 추가 |
| `templates/admin/tasks.html` | task별 템플릿 관리 섹션 추가 |
| `requirements.txt` | `pypdf` 제거 (불필요) |

---

### 엔드포인트

```
POST /worker/task/{task_id}/upload
  - multipart/form-data, file 필드 (.txt / .pdf / .docx)
  - 텍스트 추출 후 최대 2000자 반환
  - HTMX partial: textarea에 추출 텍스트 채움

POST /admin/templates   {task_id, title, content}
DELETE /admin/templates/{id}
```

---

### 문서 업로드 구현

`chat.completions` 대신 **OpenAI Responses API로 통일**. 문서 유무에 따라 tool만 다르게:

```python
# 파일 업로드 → 벡터스토어
async def upload_to_vectorstore(file: UploadFile) -> str:
    content = await file.read()
    vs = client.vector_stores.create()
    client.vector_stores.files.upload(vs.id, file=(file.filename, content))
    return vs.id  # vector_store_id 반환

# 초안 생성 (Responses API 통일)
async def generate_draft(topic, text_logic, prompt_input, vector_store_id=None):
    tools = []
    if vector_store_id:
        tools = [{"type": "file_search", "vector_store_ids": [vector_store_id]}]
    response = client.responses.create(
        model="gpt-4o",
        tools=tools or None,
        input=[{"role": "user", "content": f"힌트: {prompt_input}"}],
        instructions=system_prompt,
    )
    return response.output_text, response.usage.total_tokens
```

DB: `sentences.vector_store_id VARCHAR(100)` 컬럼 추가 (마이그레이션)

---

### 작업자 UI (task.html 변경)

현재 textarea 위에 두 섹션 추가:

1. **템플릿 선택** (task에 템플릿이 있을 때만 표시)
   - 가로 스크롤 버튼 목록 (title 표시)
   - 클릭 → textarea에 content 채움 (JS onclick)

2. **문서 업로드** 버튼
   - 📎 버튼 → hidden file input 트리거
   - HTMX로 `/upload` POST → 응답 텍스트 → textarea 채움

---

### 구현 순서

1. `schema.sql` + DB 마이그레이션
2. `services/db_service.py` — template CRUD 추가
3. `routers/worker.py` — upload 엔드포인트 추가
4. `routers/admin.py` — template CRUD 엔드포인트 추가
5. `templates/worker/task.html` — 템플릿 카드 + 업로드 UI
6. `templates/admin/tasks.html` — 템플릿 관리 섹션
7. `requirements.txt` — pypdf 추가

---

### 검증

```bash
# 서버 실행 후 브라우저에서
# 1. 관리자 → /admin/tasks → 템플릿 추가 확인
# 2. 작업자 → /worker/task/{id} → 템플릿 선택 → textarea 채워지는지 확인
# 3. 작업자 → 파일 업로드 → textarea에 텍스트 추출 확인
# 4. 초안 생성 → 제출 → 정상 동작 확인
```
