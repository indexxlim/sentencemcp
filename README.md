# 문장 데이터 제작 시스템

작업자가 AI 도움을 받아 문장 데이터를 생성하고, 관리자가 검토·승인하는 웹 플랫폼.

---

## 구조도

```
+----------------------------------------------------------+
|                      브라우저 (Jinja2)                    |
|                                                          |
|   /login          /worker             /admin             |
|   로그인           작업자 화면          관리자 화면          |
|                   |- task 목록         |- 대시보드         |
|                   +- 문장 생성         |- task 관리        |
|                   (모델 선택 포함)      |- 작업자 관리      |
|                                       +- 문장 검토        |
+-------------------------+--------------------------------+
                          | HTTP (FastAPI)
+-------------------------v--------------------------------+
|                     FastAPI 백엔드                       |
|                                                          |
|   routers/auth.py  routers/worker.py  routers/admin.py  |
|        |                 |                  |            |
|        +─────────────────+──────────────────+            |
|                          |                              |
|               services/db_service.py                    |
|               services/ai_service.py                    |
|               services/similarity_service.py            |
|                    |          |           |             |
|          OpenAI Responses API  Claude API  SPLADE        |
|          (초안 생성 + file_search) (품질 검토) (유사도)   |
|          OpenAI Vector Store                             |
|          (문서 업로드 → file_search 참조)                 |
+----------------+---------------------+------------------+
                 | psycopg2            | scipy sparse
+----------------v----------+  +-------v-----------------+
|         PostgreSQL        |  |  data/114/              |
|                           |  |  splade_matrix.npz      |
|  users                    |  |  splade_sentences.txt   |
|  tasks (+ text_logic,     |  |                         |
|          output_format,   |  |  114 재난안전 수어        |
|          output_examples) |  |  데이터셋 (~13만 문장)   |
|  prompt_templates         |  +-------------------------+
|  prompt_history           |
|  sentences                |
|  |- similarity_score      |
|  |- similar_sentence      |
|  |- source_type           |
|  |- output_prompt         |
|  +- vector_store_id       |
|  ai_logs                  |
|  chat_logs                |
+---------------------------+

+----------------------------------------------------------+
|               MCP 서버 (mcp_server/server.py)            |
|                                                          |
|  Tools:                                                  |
|  |- query_sentences(task_id, worker_id, status)          |
|  |- get_worker_stats()                                   |
|  |- get_tasks(status)                                    |
|  |- get_task_detail(task_id)                             |
|  +- approve_sentence(sentence_id, approved)              |
+----------------------------------------------------------+
```

---

## 파일 구조

```
sentencemcp/
├── main.py                      # FastAPI 앱 진입점
├── database.py                  # psycopg2 커넥션 풀
├── auth.py                      # JWT (HttpOnly 쿠키)
├── models.py                    # Pydantic 모델
├── schema.sql                   # DB 초기화 스크립트
├── create_manager.py            # 관리자 계정 생성 스크립트
├── test_flow.py                 # 전체 플로우 통합 테스트
├── run.sh                       # 서버 실행 스크립트
├── requirements.txt
├── .env.example
│
├── routers/
│   ├── auth.py                  # GET/POST /login, /logout
│   ├── worker.py                # /worker, /worker/task/{id}, /worker/task/{id}/upload
│   └── admin.py                 # /admin, /admin/tasks, /admin/sentences, /admin/templates
│
├── services/
│   ├── db_service.py            # CRUD (prompt_templates, chat_logs 포함)
│   ├── ai_service.py            # OpenAI Responses API(초안+file_search) + Claude(품질 검토)
│   └── similarity_service.py   # 114 유사도 검사 (SPLADE + scipy sparse)
│
├── scripts/
│   ├── extract_114.py           # 114 JSON → sentences.txt (1회 실행)
│   └── build_vectordb.py        # sentences.txt → SPLADE sparse matrix (1회 실행)
│
├── data/
│   └── 114/
│       ├── sentences.txt        # 추출된 한국어 문장 (~18만 줄)
│       ├── splade_matrix.npz    # SPLADE 희소 벡터 행렬 (L2 정규화)
│       └── splade_sentences.txt # 행렬과 매핑된 문장+파일명
│
├── static/
│   └── htmx.min.js              # HTMX (로컬 서빙)
│
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── worker/
│   │   ├── index.html           # 할당 task 목록
│   │   ├── task.html            # 문장 생성 작업 화면 (모델 선택 + 프롬프트 유형 + 문서 업로드)
│   │   ├── draft_result.html    # AI 초안 결과 (HTMX partial, 문장별 개별 저장)
│   │   ├── upload_result.html   # 문서 업로드 완료 상태 (HTMX partial)
│   │   └── review_result.html   # 검토 결과 + 유사도 경고 (HTMX partial)
│   └── admin/
│       ├── index.html           # 대시보드
│       ├── tasks.html           # task 생성/관리 (출력 형식·예시 + 프롬프트 템플릿 관리)
│       ├── workers.html         # 작업자 계정 관리
│       └── sentences.html       # 문장 검토/승인 (유사도 표시)
│
└── mcp_server/
    └── server.py                # MCP DB 조회 서버
```

---

## 작업 흐름

```
관리자                              작업자
  |                                   |
  |- task 생성                         |
  |  (제목, 주제, text_logic,           |
  |   출력 형식, 출력 예시)              |
  |                                   |
  |- 프롬프트 유형 등록 ───────────────► |
  |- 작업자 할당 ─────────────────────► |
  |                                   |- 모델 선택 (ChatGPT / Claude)
  |                                   |- 프롬프트 유형 선택 또는 직접 입력
  |                                   |  또는 문서 업로드 (PDF/txt/docx)
  |                                   |- AI 초안 생성 (문장별 개별 저장)
  |                                   |- 문장 수정
  |                                   |- 제출
  |                                   |   |
  |                                   |   |- Claude 품질 검토 (자동)
  |                                   |   +- 114 유사도 검사 (자동)
  |                                   |       유사도 >= 50% → 제출 차단
  |                                   |
  ◄── 제출된 문장 확인 (유사도 포함) ───┘
  |
  +- 승인 / 반려
```

---

## 실행 방법

### 1. 환경 설정

```bash
cd /home/klcube/lim/mcp/sentencemcp
cp .env.example .env
```

`.env` 파일에 값 입력:

```
PGHOST=localhost
PGPORT=5432
PGDATABASE=sentencemcp
PGUSER=klcube
PGPASSWORD=비밀번호
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
JWT_SECRET=임의의_랜덤_문자열
```

### 2. 패키지 설치

```bash
conda run -n sentencemcp pip install -r requirements.txt
```

### 3. PostgreSQL 설치

PostgreSQL이 설치되어 있지 않으면:

```bash
sudo apt-get update
sudo apt-get install -y postgresql postgresql-contrib
```

설치 확인:

```bash
psql --version
pg_isready
```

### 3-1. PostgreSQL 유저 설정

PostgreSQL에 `klcube` 유저가 없거나 권한이 없으면 아래 순서대로 실행. (`setup.sh` 사용 시 자동 처리)

```bash
# postgres superuser로 접속 (/tmp에서 실행해야 Permission denied 경고 안 뜸)
cd /tmp && sudo -u postgres psql
```

psql 프롬프트에서:

```sql
-- klcube 유저 생성 (이미 있으면 생략)
CREATE USER klcube;

-- .env의 PGPASSWORD와 동일한 비밀번호 설정
ALTER USER klcube PASSWORD '여기에_비밀번호';

-- CREATEDB 권한 부여
ALTER USER klcube CREATEDB;

\q
```

> `PGHOST=localhost`로 TCP 접속 시 PostgreSQL 유저 비밀번호로 인증합니다.
> `.env`의 `PGPASSWORD`와 PostgreSQL 유저 비밀번호가 일치해야 합니다.

### 4. DB 초기화

```bash
psql -U klcube -h localhost -d postgres -c "CREATE DATABASE sentencemcp;"
psql -U klcube -h localhost -d sentencemcp -f schema.sql
```

기존 DB를 완전히 초기화하려면:

```bash
# DB 삭제 후 재생성
psql -U klcube -h localhost -d postgres -c "DROP DATABASE IF EXISTS sentencemcp;"
psql -U klcube -h localhost -d postgres -c "CREATE DATABASE sentencemcp;"
psql -U klcube -h localhost -d sentencemcp -f schema.sql
```

### 5. 114 유사도 DB 구축 (1회 실행)

```bash
# 114 데이터셋에서 한국어 문장 추출 (~18만 문장, 시간 소요)
conda run -n sentencemcp python scripts/extract_114.py

# SPLADE 희소 벡터 DB 구축 (인코딩 생성, 시간 소요)
conda run -n sentencemcp python scripts/build_vectordb.py
```

- 소스: `/raid/aihub/114_재난안전정보전달을위한수어영상데이터/data`
- 유사도 모델: `yjoonjang/splade-ko-v1` (SPLADE 희소 벡터)
- 결과물: `data/114/sentences.txt`, `data/114/splade_matrix.npz`, `data/114/splade_sentences.txt`
- SPLADE DB 없으면 서버 실행 시 유사도 검사 자동 비활성화 (나머지 기능 정상 동작)

### 6. 관리자 계정 생성

```bash
conda run -n sentencemcp python create_manager.py
```

### 6-1. 작업자 계정 생성

**방법 1**: 관리자로 로그인 후 `/admin/workers` 화면에서 생성

**방법 2**: 스크립트로 직접 생성
```bash
conda run -n sentencemcp python -c "
from database import init_db
from services.db_service import create_user
init_db()
create_user('작업자이름', '비밀번호', 'worker')
print('생성 완료')
"
```

### 7. 서버 실행

```bash
# conda 환경 활성화 후 실행 (run.sh 사용 권장)
bash run.sh

# 또는 직접 실행
conda activate sentencemcp && uvicorn main:app --reload --port 8000 --host 0.0.0.0
```

브라우저에서 `http://localhost:8000` 접속

### 8. MCP 서버 실행 (선택)

```bash
conda run -n sentencemcp python mcp_server/server.py
```

### 9. 통합 테스트

전체 플로우 자동 검증 (관리자/작업자 생성 → 로그인 → Task 생성 → 프롬프트 템플릿 생성 → AI 문장 생성 → 문서 업로드+RAG 생성 → 유사도 검사 → 제출 → 승인 → 엑셀 내보내기).

```bash
conda run -n sentencemcp python test_flow.py
```

- `ANTHROPIC_API_KEY` 없으면 Claude 검토 단계 자동 스킵 (더미값 사용)
- SPLADE DB 없으면 유사도 검사 스킵 (sim_score=0)
- 모든 단계 통과 시 `=== 모든 테스트 통과 ===` 출력
- 실패 시 해당 단계에서 즉시 종료

---

## 유사도 검사 방식

| 조건 | 처리 |
|------|------|
| `similarity_score < 0.5` | 정상 제출 |
| `similarity_score >= 0.5` | **제출 차단** (저장 안 됨) |

- 품질 점수(Claude 검토) 없음 — 유사도 기준만 사용
- 초안 생성·제출·수정 재제출 시 유사도 및 유사 문장 즉시 계산·저장
- 유사도 점수 클릭 시 가장 유사한 114 문장 토글 표시 (DB 저장값 사용, 지연 없음)
- 작업자 화면: 유사도 초과 시 차단 메시지 + 유사 문장 표시
- 관리자 화면: 문장 목록에 유사도 컬럼 표시

---

## 화면 설명

| URL | 접근 | 설명 |
|-----|------|------|
| `/login` | 전체 | 로그인 |
| `/worker` | 작업자 | 할당된 task 목록 + 본인 전체 제출 문장 목록 (체크박스 일괄 삭제, 엑셀 다운로드) |
| `/worker/task/{id}` | 작업자 | 문장 생성 작업 화면 (제출 내역 체크박스 일괄 삭제 + 수정 후 재제출 + 엑셀 다운로드) |
| `/admin` | 관리자 | 작업자별 통계 대시보드 |
| `/admin/tasks` | 관리자 | task 생성·할당·마감·삭제(closed만)·프롬프트 유형 관리 |
| `/admin/workers` | 관리자 | 계정 생성·목록 |
| `/admin/sentences` | 관리자 | 문장 검토·승인·반려 (유사도 표시) |

---

## 프롬프트 구성 요소

| 항목 | 설정 위치 | 역할 |
|------|----------|------|
| `text_logic` | task 생성 시 (관리자) | AI에게 전달되는 문장 생성 지침 (공통) |
| `output_format` | task 생성 시 (관리자) 또는 작업자 직접 수정 | 출력 형식 (예: `번호 \| 문체 \| 유형 \| 문장`) |
| `output_examples` | task 생성 시 (관리자) 또는 작업자 직접 수정 | 출력 예시 (AI에게 few-shot으로 전달) |
| 프롬프트 유형 | `/admin/tasks` 템플릿 관리 | 작업자가 선택하는 개별 상황/맥락 버튼 |
| Instruction 직접 입력 | 작업자 입력 | API `instructions=` (system)에 포함, 이전 입력 히스토리 표시 |
| User 입력 | 작업자 입력 | API `input=` (user turn)으로 전달, 비워두면 "문장을 생성해주세요." |
| 문서 업로드 | 작업자 파일 첨부 | PDF/txt/docx → OpenAI Files API 업로드 → 벡터스토어 연결 → 인덱싱 완료 대기(최대 60초) → file_search |

> `output_format`/`output_examples`는 task 기본값이 작업자 화면 **출력 형식/예시** 단일 입력칸에 자동으로 채워집니다.
> 작업자가 수정하면 수정된 값이 우선 적용되며, 해당 내용은 **AI 프롬프트 마지막에 붙여 들어갑니다.**
> 이전에 입력한 `prompt_input`과 `output_prompt`는 `prompt_history` 테이블에 별도 저장됩니다 (문장 삭제와 무관하게 유지).
> 히스토리 버튼 맨 왼쪽 **없음** 버튼으로 칸을 비울 수 있습니다.

---

## AI 모델

| 용도 | 모델 | 선택 방법 |
|------|------|----------|
| 문장 초안 생성 (OpenAI) | gpt-5.4 (Responses API) | 작업자 화면 ChatGPT 버튼 |
| 문장 초안 생성 (Anthropic) | claude-opus-4-6 | 작업자 화면 Claude 버튼 |

- OpenAI: Responses API 사용, 문서 업로드 시 `file_search` tool 자동 활성화
- Claude: Messages API 사용
- 품질 검토(Claude) 제거 — 유사도 검사만 사용

---

## 채팅 로그

모든 AI 대화는 `chat_logs` 테이블에 기록됨:
- 작업자 입력 (프롬프트) → `role: user`
- AI 응답 (초안/검토) → `role: assistant`
- 초안 생성 + 제출 검토 모두 기록

---

## text_logic 작성 예시

task 생성 시 `text_logic`에 AI 생성 지침을 작성합니다. 이 내용은 AI 시스템 프롬프트에 포함됩니다.

```
두 사람이 카페에서 나누는 일상 대화 중 한쪽이 하는 말을 1문장으로 작성하세요.
구어체를 사용하고 15~25자 내외로 작성하세요.
감탄사나 호칭으로 시작해도 좋습니다.
```

```
쇼핑몰 고객센터 상담원이 고객에게 하는 응대 문장을 작성하세요.
정중한 존댓말을 사용하고, 실제 상담에서 쓸 법한 자연스러운 표현을 사용하세요.
```

## output_format / output_examples 예시

`output_format`과 `output_examples`를 설정하면 AI가 지정된 형식으로 여러 문장을 한 번에 출력합니다. 각 줄이 개별 문장으로 저장됩니다.

**출력 형식 예시:**
```
번호 | 문체 | 유형 | 문장
```

**출력 예시:**
```
1 | 구어체 | 일상 | 오늘 날씨 진짜 좋다, 그렇지 않아?
2 | 문어체 | 공지 | 태풍 예보가 발효되었으니 외출을 자제하시기 바랍니다.
```
