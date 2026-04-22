from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from typing import Optional

from auth import get_current_user, require_admin
from services import db_service

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="templates")


def admin_user(user: dict = Depends(get_current_user)) -> dict:
    return require_admin(user)


@router.get("", response_class=HTMLResponse)
async def dashboard(request: Request, user: dict = Depends(admin_user)):
    stats = db_service.get_worker_stats()
    tasks = db_service.list_tasks()
    return templates.TemplateResponse(request, "admin/index.html", {"user": user, "stats": stats, "tasks": tasks})


# ── Task 관리 ───────────────────────────────────────────────────────────────────

@router.get("/tasks", response_class=HTMLResponse)
async def tasks_page(request: Request, user: dict = Depends(admin_user)):
    tasks = db_service.list_tasks()
    workers = db_service.list_workers()
    task_templates = {t["id"]: db_service.list_templates(t["id"]) for t in tasks}
    return templates.TemplateResponse(request, "admin/tasks.html", {
        "user": user, "tasks": tasks, "workers": workers, "task_templates": task_templates,
    })


@router.post("/tasks/create")
async def create_task(
    title: str = Form(...),
    description: str = Form(""),
    topic: str = Form(""),
    text_logic: str = Form(""),
    output_format: str = Form(""),
    output_examples: str = Form(""),
    target_count: int = Form(100),
    user: dict = Depends(admin_user),
):
    db_service.create_task(
        title=title, description=description, topic=topic,
        text_logic=text_logic, output_format=output_format, output_examples=output_examples,
        target_count=target_count, created_by=int(user["sub"]),
    )
    return RedirectResponse(url="/admin/tasks", status_code=303)


@router.post("/tasks/{task_id}/close")
async def close_task(task_id: int, user: dict = Depends(admin_user)):
    db_service.update_task_status(task_id, "closed")
    return RedirectResponse(url="/admin/tasks", status_code=303)


@router.post("/tasks/{task_id}/delete")
async def delete_task(task_id: int, user: dict = Depends(admin_user)):
    db_service.delete_task(task_id)
    return RedirectResponse(url="/admin/tasks", status_code=303)


@router.post("/tasks/{task_id}/assign")
async def assign_worker(task_id: int, worker_id: int = Form(...), user: dict = Depends(admin_user)):
    db_service.assign_worker_to_task(task_id, worker_id)
    return RedirectResponse(url="/admin/tasks", status_code=303)


@router.post("/tasks/{task_id}/templates/create")
async def create_template(
    task_id: int,
    title: str = Form(...),
    content: str = Form(...),
    user: dict = Depends(admin_user),
):
    db_service.create_template(task_id=task_id, title=title, content=content, created_by=int(user["sub"]))
    return RedirectResponse(url="/admin/tasks", status_code=303)


@router.post("/templates/{template_id}/delete")
async def delete_template(template_id: int, user: dict = Depends(admin_user)):
    db_service.delete_template(template_id)
    return RedirectResponse(url="/admin/tasks", status_code=303)


# ── 작업자 관리 ─────────────────────────────────────────────────────────────────

@router.get("/workers", response_class=HTMLResponse)
async def workers_page(request: Request, user: dict = Depends(admin_user)):
    workers = db_service.list_workers()
    stats = {s["id"]: s for s in db_service.get_worker_stats()}
    return templates.TemplateResponse(request, "admin/workers.html", {"user": user, "workers": workers, "stats": stats})


@router.post("/workers/create")
async def create_worker(
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form("worker"),
    user: dict = Depends(admin_user),
):
    db_service.create_user(username, password, role)
    return RedirectResponse(url="/admin/workers", status_code=303)


# ── 문장 검토 ───────────────────────────────────────────────────────────────────

@router.get("/sentences", response_class=HTMLResponse)
async def sentences_page(
    request: Request,
    task_id: Optional[int] = None,
    worker_id: Optional[int] = None,
    status: Optional[str] = None,
    user: dict = Depends(admin_user),
):
    sentences = db_service.get_sentences(task_id=task_id, worker_id=worker_id, status=status)
    tasks = db_service.list_tasks()
    workers = db_service.list_workers()
    return templates.TemplateResponse(
        request, "admin/sentences.html",
        {"user": user, "sentences": sentences, "tasks": tasks, "workers": workers,
         "filter_task": task_id, "filter_worker": worker_id, "filter_status": status},
    )


@router.post("/sentences/{sentence_id}/approve")
async def approve_sentence(sentence_id: int, user: dict = Depends(admin_user)):
    db_service.update_sentence_status(sentence_id, "approved")
    return RedirectResponse(url="/admin/sentences", status_code=303)


@router.post("/sentences/{sentence_id}/reject")
async def reject_sentence(sentence_id: int, user: dict = Depends(admin_user)):
    db_service.update_sentence_status(sentence_id, "rejected")
    return RedirectResponse(url="/admin/sentences", status_code=303)
