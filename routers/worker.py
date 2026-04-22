from fastapi import APIRouter, Depends, Form, Request, UploadFile, File, Response
from typing import List
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
import io
import openpyxl
from datetime import datetime

from auth import get_current_user
from services import db_service, ai_service, similarity_service

router = APIRouter(prefix="/worker")
templates = Jinja2Templates(directory="templates")


PAGE_SIZE = 20


def _paginate(sentences, page):
    total = len(sentences)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(1, min(page, total_pages))
    start = (page - 1) * PAGE_SIZE
    return sentences[start:start + PAGE_SIZE], page, total_pages, total


@router.get("", response_class=HTMLResponse)
async def worker_home(request: Request, page: int = 1, user: dict = Depends(get_current_user)):
    tasks = db_service.get_worker_tasks(user["sub"])
    all_sentences = db_service.get_sentences(worker_id=int(user["sub"]))
    paged, page, total_pages, total = _paginate(all_sentences, page)
    return templates.TemplateResponse(request, "worker/index.html", {
        "user": user, "tasks": tasks,
        "sentences_page": paged, "page": page, "total_pages": total_pages, "total": total,
    })


@router.get("/sentences", response_class=HTMLResponse)
async def sentences_partial(request: Request, page: int = 1, user: dict = Depends(get_current_user)):
    all_sentences = db_service.get_sentences(worker_id=int(user["sub"]))
    paged, page, total_pages, total = _paginate(all_sentences, page)
    return templates.TemplateResponse(request, "worker/sentences_table.html", {
        "sentences_page": paged, "page": page, "total_pages": total_pages, "total": total,
    })


@router.get("/task/{task_id}", response_class=HTMLResponse)
async def task_page(task_id: int, request: Request, s_page: int = 1, user: dict = Depends(get_current_user)):
    task = db_service.get_task(task_id)
    all_sentences = db_service.get_sentences(task_id=task_id, worker_id=int(user["sub"]))
    paged, s_page, s_total_pages, s_total = _paginate(all_sentences, s_page)
    prompt_templates = db_service.list_templates(task_id)
    prompt_history = db_service.get_prompt_history(task_id, int(user["sub"]))
    output_prompt_history = db_service.get_output_prompt_history(task_id, int(user["sub"]))
    return templates.TemplateResponse(request, "worker/task.html", {
        "user": user, "task": task,
        "sentences": paged, "s_page": s_page, "s_total_pages": s_total_pages, "s_total": s_total,
        "prompt_templates": prompt_templates, "prompt_history": prompt_history,
        "output_prompt_history": output_prompt_history,
    })


@router.post("/task/{task_id}/upload", response_class=HTMLResponse)
async def upload_document(
    task_id: int,
    request: Request,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    """문서 업로드 → OpenAI 벡터스토어 등록."""
    vector_store_id = await ai_service.upload_document(file)
    return templates.TemplateResponse(request, "worker/upload_result.html", {
        "vector_store_id": vector_store_id,
        "filename": file.filename,
    })


@router.post("/task/{task_id}/generate", response_class=HTMLResponse)
async def generate_draft(
    task_id: int,
    request: Request,
    prompt_input: str = Form(...),
    source_type: str = Form("manual"),
    vector_store_id: str = Form(""),
    source_filename: str = Form(""),
    model_choice: str = Form("openai"),
    output_prompt: str = Form(""),
    user_input: str = Form(""),
    user: dict = Depends(get_current_user),
):
    task = db_service.get_task(task_id)
    draft, tokens, model_name = await ai_service.generate_draft(
        topic=task["topic"] or "",
        text_logic=task["text_logic"] or "자연스러운 한국어 문장을 생성하세요.",
        prompt_input=prompt_input,
        user_input=user_input,
        model_choice=model_choice,
        vector_store_id=vector_store_id or None,
        output_prompt=output_prompt or None,
    )
    lines = [l.strip() for l in draft.splitlines() if l.strip()]
    drafts = []
    for line in lines:
        sid = db_service.create_sentence_draft(
            task_id=task_id,
            worker_id=int(user["sub"]),
            prompt_input=prompt_input,
            ai_draft=line,
            source_type=source_type,
            source_filename=source_filename,
            vector_store_id=vector_store_id,
            output_prompt=output_prompt,
        )
        parts = [p.strip() for p in line.split("|")]
        sim_text = line.rsplit("|", 1)[-1].strip() if "|" in line else line
        sim_score, sim_sentence = similarity_service.check_similarity(sim_text)
        too_similar = similarity_service.is_too_similar(sim_score)
        db_service.update_sentence_similarity(sid, sim_score, sim_sentence)
        drafts.append({
            "sentence_id": sid, "line": line, "parts": parts,
            "sim_score": sim_score, "sim_sentence": sim_sentence, "too_similar": too_similar,
        })

    worker_id = int(user["sub"])
    db_service.save_prompt_history(task_id, worker_id, prompt_input, output_prompt)
    db_service.log_ai_call(drafts[0]["sentence_id"], model_name, "generator", tokens)
    # 채팅 로그: 첫 번째 sentence_id에 전체 대화 1회 기록
    db_service.log_chat(drafts[0]["sentence_id"], worker_id, "user", model_name, prompt_input)
    db_service.log_chat(drafts[0]["sentence_id"], worker_id, "assistant", model_name, draft)
    return templates.TemplateResponse(request, "worker/draft_result.html", {
        "drafts": drafts, "task_id": task_id,
    })


@router.post("/sentence/{sentence_id}/submit", response_class=HTMLResponse)
async def submit_sentence(
    sentence_id: int,
    request: Request,
    final_text: str = Form(...),
    task_id: int = Form(...),
    user: dict = Depends(get_current_user),
):
    # | 구분자가 있으면 마지막 부분만 유사도 검사
    sim_text = final_text.rsplit("|", 1)[-1].strip() if "|" in final_text else final_text
    sim_score, sim_sentence = similarity_service.check_similarity(sim_text)

    if similarity_service.is_too_similar(sim_score):
        # 유사도 초과 → 제출 차단 (저장 안 함)
        return templates.TemplateResponse(request, "worker/review_result.html", {
            "blocked": True,
            "sim_score": sim_score,
            "sim_sentence": sim_sentence,
            "task_id": task_id,
        })

    db_service.submit_sentence(sentence_id, final_text, None, None, sim_score, sim_sentence)
    return templates.TemplateResponse(request, "worker/review_result.html", {
        "blocked": False,
        "sim_score": sim_score,
        "sim_sentence": sim_sentence,
        "task_id": task_id,
    })



@router.post("/sentence/{sentence_id}/resubmit", response_class=HTMLResponse)
async def resubmit_sentence(
    sentence_id: int,
    request: Request,
    final_text: str = Form(...),
    task_id: int = Form(...),
    user: dict = Depends(get_current_user),
):
    sim_text = final_text.rsplit("|", 1)[-1].strip() if "|" in final_text else final_text
    sim_score, sim_sentence = similarity_service.check_similarity(sim_text)
    too_similar = similarity_service.is_too_similar(sim_score)

    if not too_similar:
        db_service.submit_sentence(sentence_id, final_text, None, None, sim_score, sim_sentence)

    all_sentences = db_service.get_sentences(task_id=task_id, worker_id=int(user["sub"]))
    paged, s_page, s_total_pages, s_total = _paginate(all_sentences, 1)
    ctx = {"sentences": paged, "task_id": task_id, "s_page": s_page, "s_total_pages": s_total_pages, "s_total": s_total}
    if too_similar:
        ctx["blocked_msg"] = f"유사도 {sim_score:.0%} 초과 — 제출 차단됨 (유사 문장: {sim_sentence[:60] if sim_sentence else ''})"
    return templates.TemplateResponse(request, "worker/submissions_partial.html", ctx)


@router.get("/sentence/{sentence_id}/edit-form", response_class=HTMLResponse)
async def sentence_edit_form(sentence_id: int, request: Request, user: dict = Depends(get_current_user)):
    s = db_service.get_sentence(sentence_id)
    return templates.TemplateResponse(request, "worker/sentence_edit_form.html", {"s": s})


@router.delete("/sentence/{sentence_id}/delete")
async def delete_sentence(sentence_id: int, user: dict = Depends(get_current_user)):
    db_service.delete_sentence(sentence_id, int(user["sub"]))
    return Response(content="", status_code=200)


@router.get("/task/{task_id}/submissions", response_class=HTMLResponse)
async def submissions_partial(task_id: int, request: Request, s_page: int = 1, user: dict = Depends(get_current_user)):
    all_sentences = db_service.get_sentences(task_id=task_id, worker_id=int(user["sub"]))
    paged, s_page, s_total_pages, s_total = _paginate(all_sentences, s_page)
    return templates.TemplateResponse(request, "worker/submissions_partial.html", {
        "sentences": paged, "task_id": task_id, "s_page": s_page, "s_total_pages": s_total_pages, "s_total": s_total,
    })


@router.post("/task/{task_id}/submissions/delete-bulk", response_class=HTMLResponse)
async def delete_submissions_bulk(
    task_id: int,
    request: Request,
    sentence_ids: List[int] = Form(...),
    s_page: int = Form(1),
    user: dict = Depends(get_current_user),
):
    db_service.delete_sentences_bulk(sentence_ids, int(user["sub"]))
    all_sentences = db_service.get_sentences(task_id=task_id, worker_id=int(user["sub"]))
    paged, s_page, s_total_pages, s_total = _paginate(all_sentences, s_page)
    return templates.TemplateResponse(request, "worker/submissions_partial.html", {
        "sentences": paged, "task_id": task_id, "s_page": s_page, "s_total_pages": s_total_pages, "s_total": s_total,
    })


@router.get("/task/{task_id}/submissions/export")
async def export_task_submissions(task_id: int, user: dict = Depends(get_current_user)):
    sentences = db_service.get_sentences(task_id=task_id, worker_id=int(user["sub"]), status="submitted")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "submitted"
    ws.append(["ID", "최종 문장", "유사도", "유사 문장", "생성일시"])
    for s in sentences:
        ws.append([
            s["id"],
            s["final_text"] or s["ai_draft"] or "",
            round(s["similarity_score"], 4) if s["similarity_score"] else "",
            s["similar_sentence"] or "",
            s["created_at"].strftime("%Y-%m-%d %H:%M:%S") if s["created_at"] else "",
        ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"task{task_id}_sentences_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/sentences/export")
async def export_sentences(user: dict = Depends(get_current_user)):
    sentences = db_service.get_sentences(worker_id=int(user["sub"]), status="submitted")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "submitted"
    ws.append(["ID", "Task ID", "최종 문장", "유사도", "유사 문장", "생성일시"])
    for s in sentences:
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
    buf.seek(0)
    filename = f"sentences_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.post("/sentences/delete-bulk", response_class=HTMLResponse)
async def delete_sentences_bulk(
    request: Request,
    sentence_ids: List[int] = Form(...),
    page: int = Form(1),
    user: dict = Depends(get_current_user),
):
    db_service.delete_sentences_bulk(sentence_ids, int(user["sub"]))
    all_sentences = db_service.get_sentences(worker_id=int(user["sub"]))
    paged, page, total_pages, total = _paginate(all_sentences, page)
    return templates.TemplateResponse(request, "worker/sentences_table.html", {
        "sentences_page": paged, "page": page, "total_pages": total_pages, "total": total,
    })
