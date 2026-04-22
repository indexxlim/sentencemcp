"""
전체 플로우 통합 테스트
1.  관리자 계정 생성
2.  관리자 로그인
3.  Task 생성
4.  작업자 계정 생성
5.  작업자 Task 할당
6.  작업자 로그인
6-1. 프롬프트 템플릿 생성
7.  AI 문장 초안 생성 (output_prompt 포함)
7-1. output_prompt DB 저장 확인
7-2. 문서 업로드 + RAG 초안 생성
8.  유사도 검사 후 제출
9.  관리자 문장 승인
10. 최종 통계 확인
"""
import os
import sys
import asyncio

os.chdir(os.path.dirname(os.path.abspath(__file__)))

from database import init_db
from auth import verify_password, create_token, decode_token
from services.db_service import (
    create_user, get_user_by_username, create_task, get_task,
    assign_worker_to_task, get_worker_tasks, create_sentence_draft,
    submit_sentence, update_sentence_status, get_sentences, get_worker_stats,
    log_ai_call, create_template, list_templates,
    get_prompt_history, get_output_prompt_history, save_prompt_history,
    delete_task, update_task_status,
    update_sentence_similarity, get_sentence,
)
from services.ai_service import init_ai, generate_draft, upload_document
from services.similarity_service import init_similarity, check_similarity, is_too_similar


class _MockUploadFile:
    """FastAPI UploadFile 대체 — 테스트용."""
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self):
        return self._content

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"


def check(label: str, condition: bool):
    print(f"  {PASS if condition else FAIL}  {label}")
    if not condition:
        sys.exit(1)


# ─────────────────────────────────────────────
print("\n=== 0. DB 초기화 ===")
init_db()
init_similarity()
print("  ✓  DB 연결 성공")

# ─────────────────────────────────────────────
print("\n=== 1. 관리자 계정 생성 ===")
admin_username = "test_admin"
admin_password = "admin1234!"

existing = get_user_by_username(admin_username)
if existing:
    print(f"  -  기존 계정 재사용: {admin_username}")
    admin_id = existing["id"]
else:
    admin_id = create_user(admin_username, admin_password, "admin")
    check("관리자 계정 생성", admin_id > 0)

admin = get_user_by_username(admin_username)
check("관리자 조회", admin is not None)
check("관리자 role 확인", admin["role"] == "admin")
check("비밀번호 해시 검증", verify_password(admin_password, admin["password_hash"]))

# ─────────────────────────────────────────────
print("\n=== 2. 관리자 JWT 로그인 ===")
token = create_token(admin["id"], admin["username"], admin["role"])
payload = decode_token(token)
check("토큰 발급", token is not None)
check("토큰 sub 일치", payload["sub"] == str(admin["id"]))
check("토큰 role 확인", payload["role"] == "admin")

# ─────────────────────────────────────────────
print("\n=== 3. Task 생성 ===")
task_id = create_task(
    title="일상 대화 문장 수집 [테스트]",
    description="테스트용 task입니다.",
    topic="일상 대화",
    text_logic="두 사람이 일상적인 대화를 나누는 상황에서 한쪽이 하는 말을 1문장으로 작성하세요. 구어체를 사용하고 20자 내외로 작성하세요.",
    output_format="번호 | 문체 | 문장",
    output_examples="1. | 구어체 | 오늘 점심 뭐 먹었어?\n2. | 구어체 | 요즘 날씨가 너무 덥지 않아?",
    target_count=10,
    created_by=admin["id"],
)
check("Task 생성", task_id > 0)

task = get_task(task_id)
check("Task 조회", task is not None)
check("Task text_logic 저장", bool(task["text_logic"]))
check("Task output_format 저장", bool(task["output_format"]))
print(f"  -  text_logic: {task['text_logic'][:40]}...")
print(f"  -  output_format: {task['output_format']}")

# ─────────────────────────────────────────────
print("\n=== 4. 작업자 계정 생성 ===")
worker_username = "test_worker"
worker_password = "worker1234!"

existing_w = get_user_by_username(worker_username)
if existing_w:
    print(f"  -  기존 계정 재사용: {worker_username}")
    worker_id = existing_w["id"]
else:
    worker_id = create_user(worker_username, worker_password, "worker")
    check("작업자 계정 생성", worker_id > 0)

worker = get_user_by_username(worker_username)
check("작업자 조회", worker is not None)
check("작업자 role 확인", worker["role"] == "worker")

# ─────────────────────────────────────────────
print("\n=== 5. 작업자 Task 할당 ===")
assign_worker_to_task(task_id, worker["id"])
worker_tasks = get_worker_tasks(worker["id"])
check("Task 할당 확인", any(t["id"] == task_id for t in worker_tasks))

# ─────────────────────────────────────────────
print("\n=== 6. 작업자 JWT 로그인 ===")
w_token = create_token(worker["id"], worker["username"], worker["role"])
w_payload = decode_token(w_token)
check("작업자 토큰 발급", w_token is not None)
check("작업자 토큰 role 확인", w_payload["role"] == "worker")

# ─────────────────────────────────────────────
print("\n=== 6-1. 프롬프트 템플릿 생성 ===")
tpl_id = create_template(
    task_id=task_id,
    title="점심 대화",
    content="친구한테 오늘 점심 뭐 먹었는지 물어보는 상황",
    created_by=admin["id"],
)
check("템플릿 생성", tpl_id > 0)
tpls = list_templates(task_id)
check("템플릿 조회", any(t["id"] == tpl_id for t in tpls))
print(f"  -  템플릿: {tpls[0]['title']} — {tpls[0]['content']}")

# ─────────────────────────────────────────────
print("\n=== 7. AI 문장 초안 생성 (output_prompt 포함) ===")
init_ai()

test_output_prompt = "[출력 형식]\n번호 | 문체 | 문장\n\n[출력 예시]\n1. | 구어체 | 오늘 점심 뭐 먹었어?"
test_prompt_input = "친구한테 오늘 점심 뭐 먹었는지 물어보는 상황"

async def run_generate():
    draft, tokens, model_name = await generate_draft(
        topic=task["topic"],
        text_logic=task["text_logic"],
        prompt_input=test_prompt_input,
        user_input="5개 생성해줘",
        output_prompt=test_output_prompt,
    )
    return draft, tokens, model_name

draft, gen_tokens, model_name = asyncio.run(run_generate())
check("초안 생성", bool(draft))
check("토큰 사용 확인", gen_tokens > 0)
print(f"  -  모델: {model_name}")
print(f"  -  생성된 초안: {draft[:80]}")
print(f"  -  사용 토큰: {gen_tokens}")

lines = [l.strip() for l in draft.splitlines() if l.strip()]
check("줄 파싱", len(lines) > 0)
print(f"  -  파싱된 줄 수: {len(lines)}")

sentence_id = create_sentence_draft(
    task_id=task_id,
    worker_id=worker["id"],
    prompt_input=test_prompt_input,
    ai_draft=lines[0],
    output_prompt=test_output_prompt,
)
log_ai_call(sentence_id, model_name, "generator", gen_tokens)
check("초안 DB 저장", sentence_id > 0)

# 초안 생성 시 유사도 저장 확인
sim_text = lines[0].rsplit("|", 1)[-1].strip() if "|" in lines[0] else lines[0]
draft_sim_score, draft_sim_sentence = check_similarity(sim_text)
update_sentence_similarity(sentence_id, draft_sim_score, draft_sim_sentence)
draft_s = get_sentence(sentence_id)
check("초안 유사도 DB 저장", draft_s["similarity_score"] == draft_sim_score)
check("초안 유사 문장 DB 저장", draft_s["similar_sentence"] == draft_sim_sentence)
print(f"  -  초안 유사도: {draft_sim_score:.4f}")
if draft_sim_sentence:
    print(f"  -  유사 문장: {draft_sim_sentence[:60]}")

# ─────────────────────────────────────────────
print("\n=== 7-1. prompt_history 저장 및 조회 확인 ===")
save_prompt_history(task_id, worker["id"], test_prompt_input, test_output_prompt)

p_history = get_prompt_history(task_id, worker["id"])
check("prompt_input 히스토리 조회", len(p_history) > 0)
print(f"  -  prompt 히스토리: {p_history[0][:40]}")

op_history = get_output_prompt_history(task_id, worker["id"])
check("output_prompt 히스토리 조회", len(op_history) > 0)
check("output_prompt 내용 일치", op_history[0] == test_output_prompt)
print(f"  -  output_prompt 히스토리 수: {len(op_history)}")

# ─────────────────────────────────────────────
print("\n=== 7-2. 문서 업로드 + RAG 초안 생성 ===")

DOC_CONTENT = (
    "태풍 예보 시 국민행동요령\n\n"
    "태풍이 예보되면 다음 행동요령을 따르십시오.\n"
    "1. 창문과 출입문을 단단히 잠그고 테이프로 보강하십시오.\n"
    "2. 베란다 화분과 간판 등 낙하 위험 물건을 실내로 이동하십시오.\n"
    "3. 침수 위험 지역 주민은 즉시 대피소로 이동하십시오.\n"
    "4. 비상용 손전등, 식수, 비상식량을 3일분 이상 준비하십시오.\n"
    "5. 태풍 경보 발령 시 불필요한 외출을 절대 삼가십시오.\n"
).encode("utf-8")

async def run_upload_rag():
    mock_file = _MockUploadFile("typhoon_guide.txt", DOC_CONTENT)
    vs_id = await upload_document(mock_file)
    draft, tokens, model_name = await generate_draft(
        topic=task["topic"],
        text_logic=task["text_logic"],
        prompt_input="업로드된 문서를 참고하여 태풍 행동요령 관련 문장 생성",
        user_input="문서를 참고해서 3개 생성해줘",
        model_choice="openai",
        vector_store_id=vs_id,
        output_prompt=None,
    )
    return vs_id, draft, tokens, model_name

vs_id, rag_draft, rag_tokens, rag_model = asyncio.run(run_upload_rag())
check("벡터스토어 ID 발급", vs_id.startswith("vs_"))
check("RAG 초안 생성", bool(rag_draft))
check("RAG 토큰 사용", rag_tokens > 0)
print(f"  -  벡터스토어 ID: {vs_id}")
print(f"  -  모델: {rag_model}")
print(f"  -  RAG 초안: {rag_draft[:100]}")

# ─────────────────────────────────────────────
print("\n=== 8. 유사도 검사 후 제출 ===")
final_text = lines[0]
sim_text = final_text.rsplit("|", 1)[-1].strip() if "|" in final_text else final_text
sim_score, sim_sentence = check_similarity(sim_text)
too_similar = is_too_similar(sim_score)

if sim_score > 0:
    check("유사도 범위 (0~1)", 0.0 <= sim_score <= 1.0)
    print(f"  -  유사도: {sim_score:.4f} ({'⚠️ 임계값(50%) 초과 → 제출 차단' if too_similar else '정상'})")
    if sim_sentence:
        print(f"  -  유사 문장: {sim_sentence[:60]}...")
else:
    print("  -  SPLADE DB 없음 — 유사도 검사 스킵 (sim_score=0)")

if too_similar:
    print("  -  유사도 초과로 제출 차단 (테스트에서는 강제 통과)")

submit_sentence(sentence_id, final_text, None, None, sim_score, sim_sentence)
sentences = get_sentences(task_id=task_id, worker_id=worker["id"])
submitted = next((s for s in sentences if s["id"] == sentence_id), None)
check("제출 상태 확인", submitted is not None and submitted["status"] == "submitted")
check("최종 문장 저장", submitted["final_text"] == final_text)
check("유사도 점수 저장", submitted["similarity_score"] == sim_score)
check("유사 문장 저장", submitted["similar_sentence"] == sim_sentence)

# ─────────────────────────────────────────────
print("\n=== 8-1. 수정 후 재제출 (유사도 재검사) ===")
modified_text = final_text + " (수정됨)"
mod_sim_text = modified_text.rsplit("|", 1)[-1].strip() if "|" in modified_text else modified_text
mod_sim_score, mod_sim_sentence = check_similarity(mod_sim_text)
submit_sentence(sentence_id, modified_text, None, None, mod_sim_score, mod_sim_sentence)
resubmitted = next((s for s in get_sentences(task_id=task_id, worker_id=worker["id"]) if s["id"] == sentence_id), None)
check("재제출 문장 업데이트", resubmitted["final_text"] == modified_text)
check("재제출 유사도 재계산 저장", resubmitted["similarity_score"] == mod_sim_score)
print(f"  -  수정 후 유사도: {mod_sim_score:.4f}")

# ─────────────────────────────────────────────
print("\n=== 9. 관리자 문장 승인 ===")
update_sentence_status(sentence_id, "approved")
sentences_after = get_sentences(task_id=task_id)
approved = next((s for s in sentences_after if s["id"] == sentence_id), None)
check("승인 상태 확인", approved["status"] == "approved")

# ─────────────────────────────────────────────
print("\n=== 10. 최종 통계 확인 ===")
stats = get_worker_stats()
worker_stat = next((s for s in stats if s["id"] == worker["id"]), None)
check("통계 조회", worker_stat is not None)
check("승인 수 반영", worker_stat["approved"] >= 1)
print(f"  -  {worker_username}: 전체={worker_stat['total']}, 승인={worker_stat['approved']}")

# ─────────────────────────────────────────────
print("\n=== 11. 작업자 전체 문장 조회 (task_id 무관) ===")
all_worker_sentences = get_sentences(worker_id=worker["id"])
check("worker_id로 전체 문장 조회", len(all_worker_sentences) >= 1)
check("sentence_id 포함 확인", any(s["id"] == sentence_id for s in all_worker_sentences))
print(f"  -  전체 문장 수: {len(all_worker_sentences)}")

# ─────────────────────────────────────────────
print("\n=== 12. Task 삭제 (closed만 허용) ===")
update_task_status(task_id, "closed")
delete_task(task_id)
task_after = get_task(task_id)
check("closed task 삭제", task_after is None)

# task 삭제 후 worker_id로 여전히 문장 조회 가능한지 확인
sentences_after_delete = get_sentences(worker_id=worker["id"])
check("task 삭제 후 worker 문장 조회 유지", any(s["id"] == sentence_id for s in sentences_after_delete))
print(f"  -  task 삭제 후 조회된 문장 수: {len(sentences_after_delete)}")

# ─────────────────────────────────────────────
print("\n=== 13. 엑셀 내보내기 (submitted 문장) ===")
import io, openpyxl
submitted_sentences = get_sentences(worker_id=worker["id"], status="submitted")
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["ID", "Task ID", "최종 문장", "유사도", "유사 문장", "생성일시"])
for s in submitted_sentences:
    ws.append([
        s["id"],
        s["task_id"] or "",
        s["final_text"] or s["ai_draft"] or "",
        round(s["similarity_score"], 4) if s["similarity_score"] else "",
        s["similar_sentence"] or "",
        s["created_at"].strftime("%Y-%m-%d %H:%M:%S") if s["created_at"] else "",
    ])
buf = io.BytesIO()
wb.save(buf)
check("엑셀 생성 (submitted 문장)", buf.tell() > 0)
check("엑셀 행 수 일치", ws.max_row - 1 == len(submitted_sentences))
print(f"  -  submitted 문장 수: {len(submitted_sentences)}, 엑셀 크기: {buf.tell()} bytes")

# ─────────────────────────────────────────────
print("\n\033[92m=== 모든 테스트 통과 ===\033[0m\n")
